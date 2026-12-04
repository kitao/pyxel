import pyxel

from .components import Surface, button, label, number
from .ui import Dialog, SelectionGrid


def counts_dialog(app, fields, accept):
    width = 108
    height = 45 + len(fields) * 20
    d = Dialog(
        (480 - width) // 2,
        (360 - height) // 2,
        width,
        height,
        title="Counts",
        name="Counts",
    )
    controls = []

    def refresh(*_):
        try:
            values = [field.edit_value() for field in controls]
        except ValueError:
            ok.enabled = False
        else:
            ok.enabled = any(v != spec[1] for v, spec in zip(values, fields))

    for i, (name, value, lo, hi) in enumerate(fields):
        label(d.body, 6, 4 + i * 20, name.upper())
        controls.append(
            number(
                d.body,
                width - 31,
                4 + i * 20,
                value,
                lo,
                hi,
                refresh,
                width=17,
                name=name,
            )
        )

    def confirm():
        if not all(control.validate_edit() for control in controls):
            return
        for control in controls:
            control.finish_edit()
        if not ok.enabled:
            return
        result = [field.value for field in controls]
        d.router.close(d)
        accept(result)

    button(
        d.body,
        6,
        height - 41,
        lambda: d.router.close(d),
        text="CANCEL",
        cancel=True,
        width=47,
    )
    ok = button(d.body, 55, height - 41, confirm, text="APPLY", width=47, primary=True)
    for field in controls:
        field.bind(draft=refresh)
    refresh()
    d.bind(on_accept=lambda _: confirm())
    d.show(app.root)
    return d


class ResizeDialog(Dialog):
    def __init__(self, app, page):
        super().__init__(
            52, 70, 249, 223, title=f"Resize Image {page.bank}", name="Resize"
        )
        self.app, self.page = app, page
        source = page.resource
        self.old_width, self.old_height = source.width, source.height
        b = self.body
        label(b, 6, 4, "WIDTH")
        self.w_field = number(
            b, 29, 4, source.width, 8, 1024, self.refresh, width=21, name="Width"
        )
        label(b, 60, 4, "PX", color=5)
        label(b, 75, 4, "HEIGHT")
        self.h_field = number(
            b, 102, 4, source.height, 8, 1024, self.refresh, width=21, name="Height"
        )
        label(b, 133, 4, "PX", color=5)
        label(b, 6, 22, "KEEP")
        self.anchors = b.add_widget(
            SelectionGrid(
                28,
                25,
                30,
                30,
                items=range(9),
                columns=3,
                cell_width=10,
                cell_height=10,
                paint=self.paint_anchor,
            )
        )
        self.anchors.value = 0
        b.add_widget(Surface(76, 25, 163, 96, self.preview))
        self.adds = label(b, 6, 121, "ADDS NOTHING", width=238)
        self.cuts = label(b, 6, 132, "CUTS NOTHING", width=238, color=5)
        references = [
            str(k)
            for k, tm in enumerate(pyxel.tilemaps)
            if tm.imgsrc == page.bank
            and any(
                tm.pget(x, y) != (0, 0)
                for y in range(0, tm.height, 8)
                for x in range(0, tm.width, 8)
            )
        ]
        self.references = label(
            b,
            6,
            117,
            "TILEMAP " + ", ".join(references) + " USES TILES FROM THIS IMAGE"
            if references
            else "NO TILEMAP USES THIS IMAGE",
            width=234,
        )
        button(
            b,
            147,
            182,
            lambda: self.router.close(self),
            text="CANCEL",
            cancel=True,
            width=47,
        )
        self.apply = button(
            b, 196, 182, self.confirm, text="RESIZE", width=47, primary=True
        )
        self.apply.enabled = False
        for field in (self.w_field, self.h_field):
            field.bind(draft=self.refresh)
        self.refresh()
        self.bind(on_accept=lambda _: self.confirm())
        self.show(app.root)

    def refresh(self, *_):
        try:
            width, height = self.w_field.edit_value(), self.h_field.edit_value()
        except ValueError:
            self.apply.enabled = False
            return
        self.preview_size = width, height
        dw, dh = width - self.old_width, height - self.old_height
        y = 22 + max(72, min(max(height, self.old_height) // 4, 96) + 8)
        self.adds.y, self.cuts.y, self.references.y = y, y + 9, y + 18
        self.cuts.color = 8 if dw < 0 or dh < 0 else 5
        self.adds.text = (
            f"ADDS {max(0, dw)} PX ACROSS, {max(0, dh)} PX DOWN"
            if dw > 0 or dh > 0
            else "ADDS NOTHING"
        )
        self.cuts.text = (
            f"CUTS {max(0, -dw)} PX ACROSS, {max(0, -dh)} PX DOWN"
            if dw < 0 or dh < 0
            else "CUTS NOTHING"
        )
        self.apply.enabled = bool(dw or dh)

    def paint_anchor(self, c, i, x, y, w, h, sel):
        c.frame(x, y, 9, 9, 1 if sel else 7)

    def offset(self):
        anchor = self.anchors.value
        return (
            (self.preview_size[0] - self.old_width) * (anchor % 3) // 2,
            (self.preview_size[1] - self.old_height) * (anchor // 3) // 2,
        )

    def preview(self, c, w):
        dx, dy = self.offset()
        ox, oy = max(0, -dx) // 4, max(0, -dy) // 4
        obj = self.page.resource
        for y in range(min(obj.height // 4, w.height - oy)):
            for x in range(min(obj.width // 4, w.width - ox)):
                c.pset(x + ox, y + oy, 16 + obj.pget(x * 4, y * 4))
        c.rectb(ox, oy, obj.width // 4, obj.height // 4, 13)
        c.rectb(
            max(0, dx) // 4,
            max(0, dy) // 4,
            self.preview_size[0] // 4,
            self.preview_size[1] // 4,
            1,
        )

    def confirm(self):
        if not self.router.finish_edits() or not self.apply.enabled:
            return
        dx, dy = self.offset()
        image = pyxel.Image(self.w_field.value, self.h_field.value)
        image.blt(dx, dy, self.page.resource, 0, 0, self.old_width, self.old_height)
        self.page.forget_bank_history(self.page.bank)
        self.page.selection = self.page.mark = None
        self.page.sync_actions()
        pyxel.images[self.page.bank] = image
        self.page.set_zoom(self.page.zoom)
        self.page.refresh_mode()
        self.app.invalidate_art()
        self.router.close(self)
