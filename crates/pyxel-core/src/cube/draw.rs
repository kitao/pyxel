// Drawing formulas use conventional x/y/z/u/v component names.
#![allow(clippy::many_single_char_names)]

// World-space geometry shares projection and clipping; circles and text rasterize in screen space.

use std::sync::OnceLock;

use crate::canvas::Canvas;
use crate::cube::camera::RcCamera;
use crate::cube::mat4::Mat4;
use crate::cube::primitive::{
    self, Primitive, CULL_BACK, CULL_FRONT, CULL_NONE, MODE_LINES, MODE_POINTS, MODE_TRIANGLES,
};
use crate::cube::raster::{
    dither_pick, edge_function, face_shade_level, lookup_ramp, matmul, narrow_face_normal,
    rasterize_border_line, rasterize_circle_border, rasterize_circle_filled, rasterize_line,
    rasterize_textured_triangle, rasterize_triangle, screen_circle, sprite_corners, tri_normal,
    world_to_screen, write_pixel, ClipRect, ScreenPlane, F32_PIXEL_LIMIT,
};
use crate::cube::scene::DrawContext;
use crate::cube::shading::Shading;
use crate::cube::vec3::{sum_wide_products, Vec3};
use crate::font::Font;
use crate::image::{Color, Image, RcImage};
use crate::settings::{FONT_HEIGHT, FONT_WIDTH, MAX_FONT_CODE, MIN_FONT_CODE, NUM_FONT_COLS};

type ScreenPoint = (f32, f32, f32);

#[derive(Clone, Copy)]
struct ClipVertex {
    world: Vec3,
    uv: (f32, f32),
}

#[derive(Clone, Copy)]
struct ProjectedClipVertex {
    screen: ScreenPoint,
    uv: (f32, f32),
}

// Clipping a triangle against one plane produces at most four vertices.
#[derive(Clone, Copy)]
struct ClippedTriangle {
    vertices: [ClipVertex; 4],
    len: usize,
}

// A screen-space triangle clipped against four sides has at most seven vertices.
#[derive(Clone, Copy)]
struct ProjectedPolygon {
    vertices: [ProjectedClipVertex; 7],
    len: usize,
}

impl ProjectedPolygon {
    fn from_triangle(vertices: [ProjectedClipVertex; 3]) -> Self {
        let mut polygon = Self {
            vertices: [vertices[0]; 7],
            len: 3,
        };
        polygon.vertices[..3].copy_from_slice(&vertices);
        polygon
    }
}

// Internal billboard modes for camera-facing draw commands
pub const BILLBOARD_OFF: i32 = 0;
pub const BILLBOARD_ON: i32 = 1;

pub type Uvs = ((f32, f32), (f32, f32), (f32, f32), (f32, f32));

// Per-call shading, depth, dither, and billboard state passed to rasterizers
#[derive(Clone, Copy)]
pub struct DrawState<'a> {
    pub shaded: bool,
    pub dither_alpha: f32,
    pub depth_test: bool,
    pub depth_write: bool,
    pub billboard: i32,
    pub shading: Option<&'a Shading>,
}

impl DrawState<'_> {
    pub fn unshaded() -> Self {
        Self {
            shaded: false,
            dither_alpha: 1.0,
            depth_test: true,
            depth_write: true,
            billboard: BILLBOARD_OFF,
            shading: None,
        }
    }
}

// Signed area of the triangle in Y-down screen space. Front faces (CCW in
// world space) project to a negative area; back faces project to positive.
#[inline]
fn signed_screen_area(p0: (f32, f32, f32), p1: (f32, f32, f32), p2: (f32, f32, f32)) -> f32 {
    edge_function((p0.0, p0.1), (p1.0, p1.1), (p2.0, p2.1))
}

// Decide whether to skip a face under the given cull mode. Degenerate
// faces (area == 0) are skipped under any non-NONE cull, matching the
// convention that they have no front side to draw.
#[inline]
fn should_cull(area: f32, cull: i32) -> bool {
    (cull == CULL_BACK && area >= 0.0) || (cull == CULL_FRONT && area <= 0.0)
}

fn apply_draw_state(ctx: &mut DrawContext, state: &DrawState) {
    ctx.dither_alpha = state.dither_alpha.clamp(0.0, 1.0);
    ctx.depth_test = state.depth_test;
    ctx.depth_write = state.depth_write;
}

fn prepare_draw(ctx: &mut DrawContext, world_mat: &Mat4, state: &DrawState) -> Mat4 {
    apply_draw_state(ctx, state);
    apply_billboard(world_mat, ctx, state.billboard)
}

// The camera's viewing direction is its camera-to-world transform's -Z column.
// Positive offsets push depth away from the camera.
fn depth_offset_shift(camera: &RcCamera, offset: f32) -> Vec3 {
    if offset == 0.0 {
        return Vec3 {
            x: 0.0,
            y: 0.0,
            z: 0.0,
        };
    }

    let cam = rc_ref!(camera);
    let m = rc_ref!(&cam.transform).data;
    Vec3 {
        x: -m[0][2] * offset,
        y: -m[1][2] * offset,
        z: -m[2][2] * offset,
    }
}

// Only depth changes; the original screen position and size are preserved.
// A zero shift avoids the second projection.
fn project_offset(
    pos: &Vec3,
    vp: &[[f32; 4]; 4],
    clip_row: &[f32; 4],
    vp_x: f32,
    vp_y: f32,
    vp_w: f32,
    vp_h: f32,
    shift: &Vec3,
) -> Option<(f32, f32, f32)> {
    let p = world_to_screen(pos, vp, clip_row, vp_x, vp_y, vp_w, vp_h)?;
    if shift.x == 0.0 && shift.y == 0.0 && shift.z == 0.0 {
        return Some(p);
    }

    let shifted = Vec3 {
        x: pos.x + shift.x,
        y: pos.y + shift.y,
        z: pos.z + shift.z,
    };
    match world_to_screen(&shifted, vp, clip_row, vp_x, vp_y, vp_w, vp_h) {
        Some(d) => Some((p.0, p.1, d.2)),
        None => Some(p),
    }
}

// View-space distance in front of the camera plane (raster::camera_clip_row).
fn clip_front(pos: &Vec3, clip_row: &[f32; 4]) -> f32 {
    clip_row[0] * pos.x + clip_row[1] * pos.y + clip_row[2] * pos.z + clip_row[3]
}

fn lerp_world(a: &Vec3, b: &Vec3, t: f32) -> Vec3 {
    a.lerp_value(b, t)
}

fn lerp_clip_vertex(a: ClipVertex, b: ClipVertex, t: f32) -> ClipVertex {
    let lerp_uv = |from: f32, to: f32| {
        let value = from + (to - from) * t;
        if !value.is_finite() && from.is_finite() && to.is_finite() && t.is_finite() {
            (f64::from(from) + (f64::from(to) - f64::from(from)) * f64::from(t)) as f32
        } else {
            value
        }
    };

    ClipVertex {
        world: lerp_world(&a.world, &b.world, t),
        uv: (lerp_uv(a.uv.0, b.uv.0), lerp_uv(a.uv.1, b.uv.1)),
    }
}

fn clip_edge_to_near(
    a: ClipVertex,
    b: ClipVertex,
    front_a: f32,
    front_b: f32,
    near: f32,
) -> ClipVertex {
    let offset = near - front_a;
    let delta = front_b - front_a;
    // Subtraction and fraction rounding can erase near within the endpoints' f32 spacing.
    let near_lost =
        near != 0.0 && near.abs() <= 2.0 * f32::EPSILON * front_a.abs().max(front_b.abs());
    if (offset.is_finite() && delta.is_finite() && !near_lost)
        || !(front_a.is_finite() && front_b.is_finite() && near.is_finite())
    {
        return lerp_clip_vertex(a, b, offset / delta);
    }

    // Compute the intersection directly; even a f64 fraction can lose near here.
    let intersect = |from: f32, to: f32| {
        (sum_wide_products([(from, front_b), (-to, front_a), (to, near), (-from, near)])
            / (f64::from(front_b) - f64::from(front_a))) as f32
    };
    ClipVertex {
        world: Vec3 {
            x: intersect(a.world.x, b.world.x),
            y: intersect(a.world.y, b.world.y),
            z: intersect(a.world.z, b.world.z),
        },
        uv: (intersect(a.uv.0, b.uv.0), intersect(a.uv.1, b.uv.1)),
    }
}

// Clip before perspective division: vertices near the camera origin project
// to huge coordinates and lose precision in coverage and depth interpolation.
fn clip_triangle_to_near(
    vertices: [ClipVertex; 3],
    clip_row: &[f32; 4],
    near: f32,
) -> ClippedTriangle {
    let mut clipped = ClippedTriangle {
        vertices: [vertices[0]; 4],
        len: 0,
    };

    for i in 0..3 {
        let prev = vertices[(i + 2) % 3];
        let curr = vertices[i];
        let prev_front = clip_front(&prev.world, clip_row);
        let curr_front = clip_front(&curr.world, clip_row);
        let prev_inside = prev_front >= near;
        let curr_inside = curr_front >= near;

        if prev_inside != curr_inside {
            clipped.vertices[clipped.len] =
                clip_edge_to_near(prev, curr, prev_front, curr_front, near);
            clipped.len += 1;
        }
        if curr_inside {
            clipped.vertices[clipped.len] = curr;
            clipped.len += 1;
        }
    }

    clipped
}

fn project_clipped_vertices(
    vertices: &ClippedTriangle,
    ctx: &DrawContext,
    z_shift: &Vec3,
) -> Option<ProjectedPolygon> {
    let empty = ProjectedClipVertex {
        screen: (0.0, 0.0, 0.0),
        uv: (0.0, 0.0),
    };
    let mut out = ProjectedPolygon {
        vertices: [empty; 7],
        len: 0,
    };

    for &vertex in &vertices.vertices[..vertices.len] {
        let screen = project_offset(
            &vertex.world,
            &ctx.vp,
            &ctx.clip_row,
            ctx.vp_x,
            ctx.vp_y,
            ctx.vp_w,
            ctx.vp_h,
            z_shift,
        )?;
        out.vertices[out.len] = ProjectedClipVertex {
            screen,
            uv: vertex.uv,
        };
        out.len += 1;
    }

    Some(out)
}

// Clip projected attributes together so affine UV and depth interpolation stay
// unchanged. Wide intersections avoid cancellation at distant offscreen vertices.
fn clip_projected_triangle(
    vertices: [ProjectedClipVertex; 3],
    clip: crate::cube::raster::ClipRect,
) -> ProjectedPolygon {
    let mut polygon = ProjectedPolygon::from_triangle(vertices);

    for (axis, boundary, sign) in [
        (0, clip.left as f32, 1.0),
        (0, clip.right as f32 + 1.0, -1.0),
        (1, clip.top as f32, 1.0),
        (1, clip.bottom as f32 + 1.0, -1.0),
    ] {
        let coordinate = |v: ProjectedClipVertex| if axis == 0 { v.screen.0 } else { v.screen.1 };
        if polygon.vertices[..polygon.len]
            .iter()
            .all(|&v| sign * (f64::from(coordinate(v)) - f64::from(boundary)) >= 0.0)
        {
            continue;
        }

        let input = polygon;
        polygon.len = 0;
        for i in 0..input.len {
            let prev = input.vertices[(i + input.len - 1) % input.len];
            let curr = input.vertices[i];
            let prev_distance = sign * (f64::from(coordinate(prev)) - f64::from(boundary));
            let curr_distance = sign * (f64::from(coordinate(curr)) - f64::from(boundary));
            if (prev_distance >= 0.0) != (curr_distance >= 0.0) {
                let t = prev_distance / (prev_distance - curr_distance);
                let lerp =
                    |a: f32, b: f32| (f64::from(a) + (f64::from(b) - f64::from(a)) * t) as f32;
                let mut intersection = ProjectedClipVertex {
                    screen: (
                        lerp(prev.screen.0, curr.screen.0),
                        lerp(prev.screen.1, curr.screen.1),
                        lerp(prev.screen.2, curr.screen.2),
                    ),
                    uv: (lerp(prev.uv.0, curr.uv.0), lerp(prev.uv.1, curr.uv.1)),
                };
                if axis == 0 {
                    intersection.screen.0 = boundary;
                } else {
                    intersection.screen.1 = boundary;
                }
                polygon.vertices[polygon.len] = intersection;
                polygon.len += 1;
            }
            if curr_distance >= 0.0 {
                polygon.vertices[polygon.len] = curr;
                polygon.len += 1;
            }
        }
        if polygon.len < 3 {
            break;
        }
    }

    polygon
}

fn draw_projected_triangle(
    ctx: &mut DrawContext,
    vertices: [ProjectedClipVertex; 3],
    cull: i32,
    normal: Option<&Vec3>,
    col_flat: i32,
    col_image: Option<&RcImage>,
    texture_snapshot: &mut Option<RcImage>,
    colkey: Option<i32>,
    state: DrawState,
) {
    let real = ctx.clip;
    let outlined = !ctx.frozen_styles.is_empty();
    let (width, height) = (ctx.depth_w, ctx.depth_h);
    let mut draw_in = |polygon: &ProjectedPolygon, clip: ClipRect| {
        for i in 1..polygon.len.saturating_sub(1) {
            draw_clipped_triangle(
                ctx,
                clip,
                [
                    polygon.vertices[0],
                    polygon.vertices[i],
                    polygon.vertices[i + 1],
                ],
                cull,
                normal,
                col_flat,
                col_image,
                texture_snapshot,
                colkey,
                state,
            );
        }
    };
    draw_in(&clip_projected_triangle(vertices, real), real);
    if !outlined || real.left > real.right || real.top > real.bottom {
        return;
    }
    let crosses = [
        vertices.iter().any(|v| v.screen.0 < real.left as f32),
        vertices
            .iter()
            .any(|v| v.screen.0 > real.right as f32 + 1.0),
        vertices.iter().any(|v| v.screen.1 < real.top as f32),
        vertices
            .iter()
            .any(|v| v.screen.1 > real.bottom as f32 + 1.0),
    ];
    let wide = vertices
        .iter()
        .any(|v| v.screen.0.abs().max(v.screen.1.abs()) > F32_PIXEL_LIMIT);
    for (margin, crosses) in real.outline_margins().into_iter().zip(crosses) {
        if crosses {
            let polygon = match margin.outline_source(width, height, wide) {
                Some(source) => clip_projected_triangle(vertices, source),
                None => ProjectedPolygon::from_triangle(vertices),
            };
            draw_in(&polygon, margin);
        }
    }
}

fn draw_clipped_triangle(
    ctx: &mut DrawContext,
    clip: ClipRect,
    vertices: [ProjectedClipVertex; 3],
    cull: i32,
    normal: Option<&Vec3>,
    col_flat: i32,
    col_image: Option<&RcImage>,
    texture_snapshot: &mut Option<RcImage>,
    colkey: Option<i32>,
    state: DrawState,
) {
    if ctx.dither_alpha <= 0.0 {
        return;
    }
    let [a, b, c] = vertices;
    if cull != CULL_NONE {
        let area = signed_screen_area(a.screen, b.screen, c.screen);
        if should_cull(area, cull) {
            return;
        }
    }

    let depth_w = ctx.depth_w;
    let dither_alpha = ctx.dither_alpha;
    let depth_test = ctx.depth_test;
    let depth_write = ctx.depth_write;

    if let Some(img_rc) = col_image {
        // Copy only when a triangle reaches drawing, then retain the original
        // texture across every subsequent triangle of this self-textured draw.
        let img_rc: &RcImage = if std::rc::Rc::ptr_eq(img_rc, &ctx.target) {
            texture_snapshot.get_or_insert_with(|| new_rc_type!(rc_ref!(img_rc).clone()))
        } else {
            img_rc
        };
        let img_ref = rc_ref!(img_rc);
        if img_ref.width() == 0 || img_ref.height() == 0 {
            return;
        }

        if let Some(normal) = normal {
            let shading = state.shading.unwrap();
            let direction = rc_ref!(&shading.direction);
            let level = face_shade_level(&direction, Some(normal));
            let sampler = make_shaded_sampler(&img_ref, shading, level, colkey);
            let mut target_mut = rc_mut!(&ctx.target);
            let depth = ctx.depth.as_mut_slice();
            rasterize_textured_triangle(
                &mut target_mut,
                depth,
                depth_w,
                a.screen,
                b.screen,
                c.screen,
                a.uv,
                b.uv,
                c.uv,
                &sampler,
                clip,
                dither_alpha,
                depth_test,
                depth_write,
            );
        } else {
            let sampler = make_image_sampler(&img_ref, colkey);
            let mut target_mut = rc_mut!(&ctx.target);
            let depth = ctx.depth.as_mut_slice();
            rasterize_textured_triangle(
                &mut target_mut,
                depth,
                depth_w,
                a.screen,
                b.screen,
                c.screen,
                a.uv,
                b.uv,
                c.uv,
                &sampler,
                clip,
                dither_alpha,
                depth_test,
                depth_write,
            );
        }
    } else {
        let entry = match normal {
            Some(normal) => lookup_ramp(state.shading.unwrap(), col_flat, Some(normal)),
            None => (col_flat, col_flat),
        };
        let mut target_mut = rc_mut!(&ctx.target);
        let depth = ctx.depth.as_mut_slice();
        rasterize_triangle(
            &mut target_mut,
            depth,
            depth_w,
            a.screen,
            b.screen,
            c.screen,
            entry.0 as u8,
            entry.1 as u8,
            clip,
            dither_alpha,
            depth_test,
            depth_write,
        );
    }
}

fn project_line_segment(
    p0: &Vec3,
    p1: &Vec3,
    ctx: &DrawContext,
    z_shift: &Vec3,
) -> Option<(ScreenPoint, ScreenPoint)> {
    let near = rc_ref!(&ctx.camera).near;
    let front0 = clip_front(p0, &ctx.clip_row);
    let front1 = clip_front(p1, &ctx.clip_row);
    if front0 < near && front1 < near {
        return None;
    }

    let mut q0 = *p0;
    let mut q1 = *p1;
    let clipped_endpoint = || {
        clip_edge_to_near(
            ClipVertex {
                world: *p0,
                uv: (0.0, 0.0),
            },
            ClipVertex {
                world: *p1,
                uv: (0.0, 0.0),
            },
            front0,
            front1,
            near,
        )
        .world
    };
    if front0 < near {
        q0 = clipped_endpoint();
    } else if front1 < near {
        q1 = clipped_endpoint();
    }

    let s0 = project_offset(
        &q0,
        &ctx.vp,
        &ctx.clip_row,
        ctx.vp_x,
        ctx.vp_y,
        ctx.vp_w,
        ctx.vp_h,
        z_shift,
    )?;
    let s1 = project_offset(
        &q1,
        &ctx.vp,
        &ctx.clip_row,
        ctx.vp_x,
        ctx.vp_y,
        ctx.vp_w,
        ctx.vp_h,
        z_shift,
    )?;
    Some((s0, s1))
}

fn apply_billboard(world_mat: &Mat4, ctx: &DrawContext, mode: i32) -> Mat4 {
    if mode == BILLBOARD_OFF {
        return *world_mat;
    }

    let cam = rc_ref!(&ctx.camera);
    let cam_world = *rc_ref!(&cam.transform);
    // Camera basis (columns of cam_world.rot block).
    let cam_x = Vec3 {
        x: cam_world.data[0][0],
        y: cam_world.data[1][0],
        z: cam_world.data[2][0],
    };
    let cam_y = Vec3 {
        x: cam_world.data[0][1],
        y: cam_world.data[1][1],
        z: cam_world.data[2][1],
    };
    let cam_z = Vec3 {
        x: cam_world.data[0][2],
        y: cam_world.data[1][2],
        z: cam_world.data[2][2],
    };

    // Recover translation and scale from the original world matrix; we
    // only override the rotation part for billboard alignment.
    let pos = Vec3 {
        x: world_mat.data[0][3],
        y: world_mat.data[1][3],
        z: world_mat.data[2][3],
    };
    let scale = world_mat.scale_vec_value();
    let (scale_x, scale_y, scale_z) = (scale.x, scale.y, scale.z.abs());

    // Spherical (BILLBOARD_ON): adopt camera basis directly.
    let mut out = Mat4::identity_value();
    out.data[0][0] = cam_x.x * scale_x;
    out.data[1][0] = cam_x.y * scale_x;
    out.data[2][0] = cam_x.z * scale_x;
    out.data[0][1] = cam_y.x * scale_y;
    out.data[1][1] = cam_y.y * scale_y;
    out.data[2][1] = cam_y.z * scale_y;
    out.data[0][2] = cam_z.x * scale_z;
    out.data[1][2] = cam_z.y * scale_z;
    out.data[2][2] = cam_z.z * scale_z;

    // A column length can exceed f32 even when each oriented component fits.
    for (column, (basis, scale)) in [(cam_x, scale_x), (cam_y, scale_y), (cam_z, scale_z)]
        .into_iter()
        .enumerate()
    {
        if !scale.is_finite()
            && basis.is_finite()
            && world_mat.data[..3]
                .iter()
                .all(|row| row[column].is_finite())
        {
            let length = world_mat.data[..3]
                .iter()
                .map(|row| f64::from(row[column]).powi(2))
                .sum::<f64>()
                .sqrt();
            for (row, component) in [basis.x, basis.y, basis.z].into_iter().enumerate() {
                out.data[row][column] = (f64::from(component) * length) as f32;
            }
        }
    }

    out.data[0][3] = pos.x;
    out.data[1][3] = pos.y;
    out.data[2][3] = pos.z;
    out
}

// Image samplers used by textured prim TRIANGLES

fn make_image_sampler(
    img: &Image,
    colkey: Option<i32>,
) -> impl Fn(f32, f32, i32, i32) -> Option<i32> + '_ {
    let w = img.width() as f32;
    let h = img.height() as f32;
    let max_x = (img.width() as i32 - 1).max(0);
    let max_y = (img.height() as i32 - 1).max(0);

    move |u, v, _x, _y| {
        let xi = (u * w) as i32;
        let yi = (v * h) as i32;
        let xi = xi.clamp(0, max_x);
        let yi = yi.clamp(0, max_y);
        // Indices are already clamped; read directly instead of re-rounding
        // and re-clipping through pixel().
        let col = i32::from(img.canvas.read_data(xi as usize, yi as usize));
        colkey.is_none_or(|key| col != key).then_some(col)
    }
}

fn make_shaded_sampler<'a>(
    img: &'a Image,
    shading: &'a Shading,
    level: usize,
    colkey: Option<i32>,
) -> impl Fn(f32, f32, i32, i32) -> Option<i32> + 'a {
    let sample = make_image_sampler(img, colkey);
    let palette_size = shading.palette_size();

    move |u, v, x, y| {
        let base = sample(u, v, x, y)?;
        if palette_size == 0 {
            Some(base)
        } else {
            let base_idx = base.clamp(0, palette_size as i32 - 1) as usize;
            let (primary, secondary) = shading.get(base_idx, level);
            Some(i32::from(dither_pick(primary, secondary, x, y)))
        }
    }
}

// Cofactors preserve oriented normals through reflection and singular scale.
// Keep exceptional cofactors wide until the supplied face direction is selected.
struct FaceNormalTransform {
    matrix: Mat4,
    wide_matrix: Option<[[f64; 3]; 3]>,
}

impl FaceNormalTransform {
    fn new(world: &Mat4) -> Self {
        let m = &world.data;
        let factors = [
            [
                [m[1][1], m[2][2], m[1][2], m[2][1]],
                [m[1][2], m[2][0], m[1][0], m[2][2]],
                [m[1][0], m[2][1], m[1][1], m[2][0]],
            ],
            [
                [m[0][2], m[2][1], m[0][1], m[2][2]],
                [m[0][0], m[2][2], m[0][2], m[2][0]],
                [m[0][1], m[2][0], m[0][0], m[2][1]],
            ],
            [
                [m[0][1], m[1][2], m[0][2], m[1][1]],
                [m[0][2], m[1][0], m[0][0], m[1][2]],
                [m[0][0], m[1][1], m[0][1], m[1][0]],
            ],
        ];
        let mut matrix = Mat4::identity_value();
        let mut needs_width = false;
        for (row, row_factors) in factors.iter().enumerate() {
            for (col, &[a, b, c, d]) in row_factors.iter().enumerate() {
                let positive = a * b;
                let negative = c * d;
                let value = positive - negative;
                needs_width |= !value.is_finite()
                    || (!positive.is_normal() && a != 0.0 && b != 0.0)
                    || (!negative.is_normal() && c != 0.0 && d != 0.0);
                matrix.data[row][col] = value;
            }
        }
        let wide_matrix = (needs_width
            && m[..3]
                .iter()
                .all(|row| row[..3].iter().all(|v| v.is_finite())))
        .then(|| {
            factors.map(|row| {
                row.map(|[a, b, c, d]| f64::from(a) * f64::from(b) - f64::from(c) * f64::from(d))
            })
        });
        Self {
            matrix,
            wide_matrix,
        }
    }

    fn transform(&self, normal: &Vec3) -> Vec3 {
        if let Some(matrix) = &self.wide_matrix {
            if normal.is_finite() {
                return narrow_face_normal(matrix.map(|row| {
                    row[0] * f64::from(normal.x)
                        + row[1] * f64::from(normal.y)
                        + row[2] * f64::from(normal.z)
                }));
            }
        }
        let transformed = self.matrix.mul_dir_value(normal);
        if (!transformed.is_finite()
            || (!transformed.x.is_normal()
                && !transformed.y.is_normal()
                && !transformed.z.is_normal()))
            && normal.is_finite()
            && self.matrix.data[..3]
                .iter()
                .all(|row| row[..3].iter().all(|v| v.is_finite()))
        {
            // Selecting a face direction can lose range even with finite cofactors.
            let [x, y, z, _] = self.matrix.data;
            return narrow_face_normal([x, y, z].map(|row| {
                f64::from(row[0]) * f64::from(normal.x)
                    + f64::from(row[1]) * f64::from(normal.y)
                    + f64::from(row[2]) * f64::from(normal.z)
            }));
        }
        transformed
    }
}

pub fn prim(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    mode: i32,
    cull: i32,
    positions: &[f32],
    indices: Option<&[i32]>,
    normals: Option<&[f32]>,
    uvs: Option<&[f32]>,
    col_flat: i32,
    col_image: Option<&RcImage>,
    colkey: Option<i32>,
    state: DrawState,
) -> Result<(), &'static str> {
    if !positions.len().is_multiple_of(3) {
        return Err("positions length must be a multiple of 3");
    }
    let vertex_count = positions.len() / 3;
    if let Some(uvs) = uvs {
        if uvs.len() != vertex_count * 2 {
            return Err("uvs length must equal vertex_count * 2");
        }
    }

    let step_count = match indices {
        Some(idx) => idx.len(),
        None => vertex_count,
    };
    match mode {
        MODE_TRIANGLES if !step_count.is_multiple_of(3) => {
            return Err(if indices.is_some() {
                "indices length must be a multiple of 3 for MODE_TRIANGLES"
            } else {
                "positions vertex count must be a multiple of 3 for MODE_TRIANGLES"
            });
        }
        MODE_LINES if !step_count.is_multiple_of(2) => {
            return Err(if indices.is_some() {
                "indices length must be a multiple of 2 for MODE_LINES"
            } else {
                "positions vertex count must be a multiple of 2 for MODE_LINES"
            });
        }
        _ => {}
    }

    let world_mat = prepare_draw(ctx, world_mat, &state);
    let z_shift = depth_offset_shift(&ctx.camera, ctx.depth_offset);
    let lit = state.shaded && state.shading.is_some();
    let near = rc_ref!(&ctx.camera).near;

    // Cache shared indexed vertices. Lines are projected after clipping.
    ctx.vertex_cache.clear();
    ctx.vertex_cache.reserve(vertex_count);

    for i in 0..vertex_count {
        let base = i * 3;
        let local = Vec3 {
            x: positions[base],
            y: positions[base + 1],
            z: positions[base + 2],
        };
        let world = world_mat.mul_vec_value(&local);
        let screen = if mode == MODE_LINES
            || (mode == MODE_TRIANGLES && clip_front(&world, &ctx.clip_row) < near)
        {
            None
        } else {
            project_offset(
                &world,
                &ctx.vp,
                &ctx.clip_row,
                ctx.vp_x,
                ctx.vp_y,
                ctx.vp_w,
                ctx.vp_h,
                &z_shift,
            )
        };
        ctx.vertex_cache.push((world, screen));
    }

    let resolve_vertex_index = |step: usize| -> Result<usize, &'static str> {
        let raw = match indices {
            Some(idx) => idx[step],
            None => step as i32,
        };
        if raw < 0 || (raw as usize) >= vertex_count {
            return Err("indices must be within vertex range");
        }
        Ok(raw as usize)
    };

    match mode {
        MODE_TRIANGLES => {
            let face_count = step_count / 3;
            if let Some(n) = normals {
                if lit && n.len() != face_count * 3 {
                    return Err("normals length must equal face_count * 3 when shaded");
                }
            }
            if col_image.is_some() && uvs.is_none() {
                return Err("uvs must be set when col_img is an Image");
            }

            let mut texture_snapshot = None;

            let normal_mat =
                (lit && normals.is_some()).then(|| FaceNormalTransform::new(&world_mat));

            for f in 0..face_count {
                let i0 = resolve_vertex_index(f * 3)?;
                let i1 = resolve_vertex_index(f * 3 + 1)?;
                let i2 = resolve_vertex_index(f * 3 + 2)?;
                let (v0, p0) = ctx.vertex_cache[i0];
                let (v1, p1) = ctx.vertex_cache[i1];
                let (v2, p2) = ctx.vertex_cache[i2];

                let face_normal = || -> Vec3 {
                    match (normals, normal_mat.as_ref()) {
                        (Some(n), Some(mat)) => mat.transform(&Vec3 {
                            x: n[f * 3],
                            y: n[f * 3 + 1],
                            z: n[f * 3 + 2],
                        }),
                        _ => tri_normal(&v0, &v1, &v2),
                    }
                };

                let uv0 = uvs.map_or((0.0, 0.0), |uvs| (uvs[i0 * 2], uvs[i0 * 2 + 1]));
                let uv1 = uvs.map_or((0.0, 0.0), |uvs| (uvs[i1 * 2], uvs[i1 * 2 + 1]));
                let uv2 = uvs.map_or((0.0, 0.0), |uvs| (uvs[i2 * 2], uvs[i2 * 2 + 1]));
                let normal = lit.then(face_normal);

                if let (Some(p0), Some(p1), Some(p2)) = (p0, p1, p2) {
                    draw_projected_triangle(
                        ctx,
                        [
                            ProjectedClipVertex {
                                screen: p0,
                                uv: uv0,
                            },
                            ProjectedClipVertex {
                                screen: p1,
                                uv: uv1,
                            },
                            ProjectedClipVertex {
                                screen: p2,
                                uv: uv2,
                            },
                        ],
                        cull,
                        normal.as_ref(),
                        col_flat,
                        col_image,
                        &mut texture_snapshot,
                        colkey,
                        state,
                    );
                } else {
                    let clipped = clip_triangle_to_near(
                        [
                            ClipVertex { world: v0, uv: uv0 },
                            ClipVertex { world: v1, uv: uv1 },
                            ClipVertex { world: v2, uv: uv2 },
                        ],
                        &ctx.clip_row,
                        near,
                    );
                    if clipped.len < 3 {
                        continue;
                    }
                    let Some(projected) = project_clipped_vertices(&clipped, ctx, &z_shift) else {
                        continue;
                    };

                    for i in 1..projected.len - 1 {
                        draw_projected_triangle(
                            ctx,
                            [
                                projected.vertices[0],
                                projected.vertices[i],
                                projected.vertices[i + 1],
                            ],
                            cull,
                            normal.as_ref(),
                            col_flat,
                            col_image,
                            &mut texture_snapshot,
                            colkey,
                            state,
                        );
                    }
                }
            }
        }

        MODE_LINES => {
            let line_count = step_count / 2;
            let depth_w = ctx.depth_w;

            for l in 0..line_count {
                let i0 = resolve_vertex_index(l * 2)?;
                let i1 = resolve_vertex_index(l * 2 + 1)?;
                let (w0, _) = ctx.vertex_cache[i0];
                let (w1, _) = ctx.vertex_cache[i1];
                if let Some((p0, p1)) = project_line_segment(&w0, &w1, ctx, &z_shift) {
                    let mut target_mut = rc_mut!(&ctx.target);
                    let depth = ctx.depth.as_mut_slice();
                    rasterize_line(
                        &mut target_mut,
                        depth,
                        depth_w,
                        p0,
                        p1,
                        col_flat as u8,
                        col_flat as u8,
                        ctx.raster_clip,
                        ctx.dither_alpha,
                        ctx.depth_test,
                        ctx.depth_write,
                    );
                }
            }
        }

        MODE_POINTS => {
            let mut target_mut = rc_mut!(&ctx.target);
            let depth_w = ctx.depth_w;
            let depth = ctx.depth.as_mut_slice();

            for s in 0..step_count {
                let i0 = resolve_vertex_index(s)?;
                let (_, p0) = ctx.vertex_cache[i0];
                if let Some((sx, sy, sz)) = p0 {
                    let xi = sx.round() as i32;
                    let yi = sy.round() as i32;
                    if ctx.raster_clip.contains(xi, yi) {
                        write_pixel(
                            &mut target_mut,
                            depth,
                            depth_w,
                            xi,
                            yi,
                            sz,
                            col_flat as u8,
                            ctx.dither_alpha,
                            ctx.depth_test,
                            ctx.depth_write,
                        );
                    }
                }
            }
        }

        _ => return Err("mode must be MODE_TRIANGLES, MODE_LINES, or MODE_POINTS"),
    }

    Ok(())
}

// Fixed primitive borders retain their incident faces. Build adjacency once,
// then inspect only those faces when drawing each edge.
struct BorderEdge {
    vertices: [usize; 2],
    faces: [Option<[usize; 3]>; 2],
}

fn border_edges(triangles: &[i32], edges: &[i32]) -> Vec<BorderEdge> {
    edges
        .as_chunks::<2>()
        .0
        .iter()
        .map(|edge| {
            let mut faces = [None; 2];
            let mut count = 0;
            for triangle in triangles.as_chunks::<3>().0 {
                if triangle.contains(&edge[0]) && triangle.contains(&edge[1]) {
                    faces[count] = Some([
                        triangle[0] as usize,
                        triangle[1] as usize,
                        triangle[2] as usize,
                    ]);
                    count += 1;
                }
            }
            BorderEdge {
                vertices: [edge[0] as usize, edge[1] as usize],
                faces,
            }
        })
        .collect()
}

fn border_face_plane(
    ctx: &DrawContext,
    indices: [usize; 3],
    z_shift: &Vec3,
) -> Option<(ScreenPlane, bool)> {
    let make_plane = |[a, b, c]: [ScreenPoint; 3]| {
        let polygon = clip_projected_triangle(
            [a, b, c].map(|screen| ProjectedClipVertex {
                screen,
                uv: (0.0, 0.0),
            }),
            ctx.clip,
        );
        (1..polygon.len.saturating_sub(1)).find_map(|i| {
            let [a, b, c] = [
                polygon.vertices[0].screen,
                polygon.vertices[i].screen,
                polygon.vertices[i + 1].screen,
            ];
            let plane = ScreenPlane::from_triangle(a, b, c)?;
            Some((plane, !should_cull(signed_screen_area(a, b, c), CULL_BACK)))
        })
    };
    let vertices = indices.map(|i| ctx.vertex_cache[i]);
    if let [Some(a), Some(b), Some(c)] = vertices.map(|(_, screen)| screen) {
        return make_plane([a, b, c]);
    }
    let clipped = clip_triangle_to_near(
        vertices.map(|(world, _)| ClipVertex {
            world,
            uv: (0.0, 0.0),
        }),
        &ctx.clip_row,
        rc_ref!(&ctx.camera).near,
    );
    if clipped.len < 3 {
        return None;
    }
    let polygon = project_clipped_vertices(&clipped, ctx, z_shift)?;
    (1..polygon.len - 1).find_map(|i| {
        make_plane([
            polygon.vertices[0].screen,
            polygon.vertices[i].screen,
            polygon.vertices[i + 1].screen,
        ])
    })
}

fn border_planes(faces: [Option<(ScreenPlane, bool)>; 2]) -> Option<([ScreenPlane; 2], usize)> {
    match faces {
        [Some((a, true)), Some((b, true))] => Some(([a, b], 2)),
        [Some((a, true)), _] | [_, Some((a, true))] => Some(([a, a], 1)),
        [Some((a, false)), Some((b, false))] => {
            // Keep back edges for wire-only draws. Prefer the less sloped
            // incident plane over an almost edge-on face's extrapolation.
            let plane = if a.slope_squared() <= b.slope_squared() {
                a
            } else {
                b
            };
            Some(([plane, plane], 1))
        }
        [Some((plane, _)), None] | [None, Some((plane, _))] => Some(([plane, plane], 1)),
        [None, None] => None,
    }
}

fn draw_border(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    positions: &[f32],
    edges: &[BorderEdge],
    col: i32,
    state: DrawState,
) {
    let world_mat = prepare_draw(ctx, world_mat, &state);
    let z_shift = depth_offset_shift(&ctx.camera, ctx.depth_offset);
    ctx.vertex_cache.clear();
    ctx.vertex_cache.reserve(positions.len() / 3);
    let near = rc_ref!(&ctx.camera).near;
    for point in positions.as_chunks::<3>().0 {
        let world = world_mat.mul_vec_value(&Vec3 {
            x: point[0],
            y: point[1],
            z: point[2],
        });
        let screen = (clip_front(&world, &ctx.clip_row) >= near)
            .then(|| {
                project_offset(
                    &world,
                    &ctx.vp,
                    &ctx.clip_row,
                    ctx.vp_x,
                    ctx.vp_y,
                    ctx.vp_w,
                    ctx.vp_h,
                    &z_shift,
                )
            })
            .flatten();
        ctx.vertex_cache.push((world, screen));
    }

    for edge in edges {
        let (a, screen_a) = ctx.vertex_cache[edge.vertices[0]];
        let (b, screen_b) = ctx.vertex_cache[edge.vertices[1]];
        let projected = match (screen_a, screen_b) {
            (Some(a_screen), Some(b_screen)) => Some((a_screen, b_screen)),
            _ => project_line_segment(&a, &b, ctx, &z_shift),
        };
        let Some((p0, p1)) = projected else {
            continue;
        };
        let planes = border_planes(
            edge.faces
                .map(|face| face.and_then(|indices| border_face_plane(ctx, indices, &z_shift))),
        );
        let planes = planes
            .as_ref()
            .map_or(&[][..], |(planes, len)| &planes[..*len]);
        rasterize_border_line(
            &mut rc_mut!(&ctx.target),
            &mut ctx.depth,
            ctx.depth_w,
            p0,
            p1,
            col as u8,
            col as u8,
            ctx.raster_clip,
            ctx.dither_alpha,
            ctx.depth_test,
            ctx.depth_write,
            planes,
        );
    }
}

pub fn pset(ctx: &mut DrawContext, world_mat: &Mat4, local: &Vec3, col: i32, state: DrawState) {
    let positions = [local.x, local.y, local.z];
    let _ = prim(
        ctx,
        world_mat,
        MODE_POINTS,
        CULL_NONE,
        &positions,
        None,
        None,
        None,
        col,
        None,
        None,
        state,
    );
}

pub fn line(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    p1: &Vec3,
    p2: &Vec3,
    col: i32,
    state: DrawState,
) {
    let positions = [p1.x, p1.y, p1.z, p2.x, p2.y, p2.z];
    let _ = prim(
        ctx, world_mat, MODE_LINES, CULL_NONE, &positions, None, None, None, col, None, None, state,
    );
}

pub fn tri(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    p1: &Vec3,
    p2: &Vec3,
    p3: &Vec3,
    col: i32,
    state: DrawState,
) {
    let positions = [p1.x, p1.y, p1.z, p2.x, p2.y, p2.z, p3.x, p3.y, p3.z];
    let _ = prim(
        ctx,
        world_mat,
        MODE_TRIANGLES,
        CULL_NONE,
        &positions,
        None,
        None,
        None,
        col,
        None,
        None,
        state,
    );
}

pub fn trib(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    p1: &Vec3,
    p2: &Vec3,
    p3: &Vec3,
    col: i32,
    state: DrawState,
) {
    static EDGES: OnceLock<Vec<BorderEdge>> = OnceLock::new();

    let positions = [p1.x, p1.y, p1.z, p2.x, p2.y, p2.z, p3.x, p3.y, p3.z];
    let edges = EDGES.get_or_init(|| border_edges(&[0, 1, 2], &[0, 1, 1, 2, 2, 0]));
    draw_border(ctx, world_mat, &positions, edges, col, state);
}

// Preserve ordinary per-pixel rounding; recover only a lost homogeneous range.
#[cold]
fn decal_local_point_wide(
    matrix: &[[f32; 4]; 4],
    first_x: f32,
    ny: f32,
    dx: f32,
    depth: f32,
) -> Option<[f32; 3]> {
    let point = matrix.map(|row| {
        f64::from(row[0]) * f64::from(first_x)
            + f64::from(row[1]) * f64::from(ny)
            + f64::from(row[3])
            + f64::from(row[0]) * f64::from(dx)
            + f64::from(row[2]) * f64::from(depth)
    });
    (point[3] != 0.0).then(|| {
        [
            (point[0] / point[3]) as f32,
            (point[1] / point[3]) as f32,
            (point[2] / point[3]) as f32,
        ]
    })
}

// Only rect, elli, and plane define a filled local XY surface with an explicit
// orientation. Borders are screen-width lines, not surfaces to extrude.
// Recolor receivers inside the extrusion without changing their stored depth.
fn draw_decal(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    w: f32,
    h: f32,
    ellipse: bool,
    col: i32,
    image: Option<&RcImage>,
    uvs: Uvs,
    colkey: Option<i32>,
    state: DrawState,
) {
    let distance = ctx.decal_distance.unwrap();
    if distance == 0.0 || !distance.is_finite() || ctx.vp_w <= 0.0 || ctx.vp_h <= 0.0 {
        return;
    }
    let world = prepare_draw(ctx, world_mat, &state);
    if ctx.dither_alpha <= 0.0 {
        return;
    }
    let mut world = scale_axes(&world, w * 0.5, h * 0.5, 1.0);
    // Geometry transforms, like mul_vec_value, use the affine first three rows.
    world.data[3] = [0.0, 0.0, 0.0, 1.0];
    let clip_from_local = Mat4 {
        data: matmul(&ctx.vp, &world.data),
    };
    let Some(local_from_clip) = clip_from_local.try_projective_inverse_value() else {
        return;
    };
    let bounds = decal_screen_bounds(ctx, &clip_from_local, distance);
    if bounds.left > bounds.right || bounds.top > bounds.bottom {
        return;
    }

    let shading = state.shading.filter(|_| state.shaded);
    let mut colors = (col, col);
    let mut level = None;
    if let Some(shading) = shading {
        let mut normal = tri_normal(
            &world.mul_vec_value(&Vec3 {
                x: -1.0,
                y: 1.0,
                z: 0.0,
            }),
            &world.mul_vec_value(&Vec3 {
                x: 1.0,
                y: 1.0,
                z: 0.0,
            }),
            &world.mul_vec_value(&Vec3 {
                x: -1.0,
                y: -1.0,
                z: 0.0,
            }),
        );
        if ellipse {
            normal.x = -normal.x;
            normal.y = -normal.y;
            normal.z = -normal.z;
        }
        if image.is_some() {
            level = Some(face_shade_level(
                &rc_ref!(&shading.direction),
                Some(&normal),
            ));
        } else {
            colors = lookup_ramp(shading, col, Some(&normal));
        }
    }

    let snapshot = image
        .filter(|image| std::rc::Rc::ptr_eq(image, &ctx.target))
        .map(|image| new_rc_type!(rc_ref!(image).clone()));
    let image = snapshot.as_ref().or(image);
    let image_ref = image.map(|image| rc_ref!(image));
    if image_ref
        .as_ref()
        .is_some_and(|image| image.width() == 0 || image.height() == 0)
    {
        return;
    }
    let sampler = image_ref
        .as_ref()
        .map(|image| make_image_sampler(image, colkey));

    let min_z = (-distance).min(0.0);
    let max_z = (-distance).max(0.0);
    let m = &local_from_clip.data;
    let step_x = 2.0 / ctx.vp_w;
    let first_x = (bounds.left as f32 + 0.5 - ctx.vp_x) * step_x - 1.0;
    let mut target = rc_mut!(&ctx.target);

    for y in bounds.top..=bounds.bottom {
        let ny = 1.0 - (y as f32 + 0.5 - ctx.vp_y) * 2.0 / ctx.vp_h;
        let row: [f32; 4] = std::array::from_fn(|i| m[i][0] * first_x + m[i][1] * ny + m[i][3]);
        for x in bounds.left..=bounds.right {
            let depth = ctx.depth[y as usize * ctx.depth_w as usize + x as usize];
            if !depth.is_finite() {
                continue;
            }
            let dx = (x - bounds.left) as f32 * step_x;
            let p: [f32; 4] = std::array::from_fn(|i| row[i] + m[i][0] * dx + m[i][2] * depth);
            // Homogeneous coordinates have no absolute magnitude cutoff.
            let [u, v, z] = if p[3] != 0.0 && p.iter().all(|value| value.is_finite()) {
                let inv_w = 1.0 / p[3];
                if inv_w.is_finite() {
                    [p[0] * inv_w, p[1] * inv_w, p[2] * inv_w]
                } else {
                    [p[0] / p[3], p[1] / p[3], p[2] / p[3]]
                }
            } else {
                let Some(point) = decal_local_point_wide(m, first_x, ny, dx, depth) else {
                    continue;
                };
                point
            };
            if !(-1.0..=1.0).contains(&u)
                || !(-1.0..=1.0).contains(&v)
                || !(min_z..=max_z).contains(&z)
                || (ellipse && !inside_unit_ellipse(u, v))
            {
                continue;
            }

            let color = if let Some(sampler) = &sampler {
                let (s, t) = ((u + 1.0) * 0.5, (1.0 - v) * 0.5);
                // Match plane's two triangles, including arbitrary corner UVs.
                let uv = if s + t <= 1.0 {
                    (
                        uvs.0 .0 + (uvs.1 .0 - uvs.0 .0) * s + (uvs.2 .0 - uvs.0 .0) * t,
                        uvs.0 .1 + (uvs.1 .1 - uvs.0 .1) * s + (uvs.2 .1 - uvs.0 .1) * t,
                    )
                } else {
                    (
                        uvs.3 .0
                            + (uvs.2 .0 - uvs.3 .0) * (1.0 - s)
                            + (uvs.1 .0 - uvs.3 .0) * (1.0 - t),
                        uvs.3 .1
                            + (uvs.2 .1 - uvs.3 .1) * (1.0 - s)
                            + (uvs.1 .1 - uvs.3 .1) * (1.0 - t),
                    )
                };
                let Some(base) = sampler(uv.0, uv.1, x, y) else {
                    continue;
                };
                if let (Some(shading), Some(level)) = (shading, level) {
                    let (a, b) = lookup_ramp_at_level(shading, base, level);
                    dither_pick(a, b, x, y)
                } else {
                    base as u8
                }
            } else {
                dither_pick(colors.0, colors.1, x, y)
            };
            target.outline_buffer.decal = true;
            write_pixel(
                &mut target,
                &mut ctx.depth,
                ctx.depth_w,
                x,
                y,
                depth,
                color,
                ctx.dither_alpha,
                false,
                false,
            );
            target.outline_buffer.decal = false;
        }
    }
}

fn inside_unit_ellipse(x: f32, y: f32) -> bool {
    let radius_squared = x * x + y * y;
    if radius_squared > 1.0 {
        return false;
    }
    // Keep the same polygon as ordinary elli. Most pixels lie inside its
    // incircle; only the narrow rim needs edge tests, using quadrant symmetry.
    let half_angle = std::f32::consts::PI / ELLIPSE_SEGMENTS as f32;
    if radius_squared <= half_angle.cos().powi(2) {
        return true;
    }
    let (x, y) = (x.abs(), y.abs());
    let positions = unit_ellipse_positions();
    for i in 1..=ELLIPSE_SEGMENTS / 4 {
        let (ax, ay) = (positions[i * 3], positions[i * 3 + 1]);
        let (bx, by) = (positions[(i + 1) * 3], positions[(i + 1) * 3 + 1]);
        if (bx - ax) * (y - ay) - (by - ay) * (x - ax) < 0.0 {
            return false;
        }
    }
    true
}

fn lookup_ramp_at_level(shading: &Shading, color: i32, level: usize) -> (i32, i32) {
    if shading.palette_size() == 0 {
        (color, color)
    } else {
        shading.get(
            color.clamp(0, shading.palette_size() as i32 - 1) as usize,
            level,
        )
    }
}

fn decal_screen_bounds(
    ctx: &DrawContext,
    matrix: &Mat4,
    distance: f32,
) -> crate::cube::raster::ClipRect {
    let mut min_x = f32::INFINITY;
    let mut min_y = f32::INFINITY;
    let mut max_x = f32::NEG_INFINITY;
    let mut max_y = f32::NEG_INFINITY;
    for z in [0.0, -distance] {
        for y in [-1.0, 1.0] {
            for x in [-1.0, 1.0] {
                let p = matrix.mul_vec_value(&Vec3 { x, y, z });
                let m = &matrix.data;
                let w = m[3][0] * x + m[3][1] * y + m[3][2] * z + m[3][3];
                // A volume crossing the eye plane has no finite projected bounds.
                if w <= 1e-6 || !w.is_finite() {
                    return ctx.clip;
                }
                let sx = ctx.vp_x + (p.x / w + 1.0) * 0.5 * ctx.vp_w;
                let sy = ctx.vp_y + (1.0 - p.y / w) * 0.5 * ctx.vp_h;
                min_x = min_x.min(sx);
                max_x = max_x.max(sx);
                min_y = min_y.min(sy);
                max_y = max_y.max(sy);
            }
        }
    }

    crate::cube::raster::ClipRect {
        left: (min_x.floor() as i32).max(ctx.clip.left),
        top: (min_y.floor() as i32).max(ctx.clip.top),
        right: (max_x.ceil() as i32).min(ctx.clip.right),
        bottom: (max_y.ceil() as i32).min(ctx.clip.bottom),
    }
}

// rect / rectb lay out the rectangle in world_mat's local XY plane.
pub fn rect(ctx: &mut DrawContext, world_mat: &Mat4, w: f32, h: f32, col: i32, state: DrawState) {
    if ctx.decal_distance.is_some() {
        draw_decal(
            ctx,
            world_mat,
            w,
            h,
            false,
            col,
            None,
            ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)),
            None,
            state,
        );
        return;
    }
    let scaled = scale_axes(world_mat, w * 0.5, h * 0.5, 1.0);
    let _ = prim(
        ctx,
        &scaled,
        MODE_TRIANGLES,
        CULL_NONE,
        &UNIT_RECT_POSITIONS,
        Some(&RECT_TRI_INDICES),
        None,
        None,
        col,
        None,
        None,
        state,
    );
}

pub fn rectb(ctx: &mut DrawContext, world_mat: &Mat4, w: f32, h: f32, col: i32, state: DrawState) {
    static EDGES: OnceLock<Vec<BorderEdge>> = OnceLock::new();

    let scaled = scale_axes(world_mat, w * 0.5, h * 0.5, 1.0);
    let edges = EDGES.get_or_init(|| border_edges(&RECT_TRI_INDICES, &RECT_EDGE_INDICES));
    draw_border(ctx, &scaled, &UNIT_RECT_POSITIONS, edges, col, state);
}

pub fn elli(ctx: &mut DrawContext, world_mat: &Mat4, w: f32, h: f32, col: i32, state: DrawState) {
    if ctx.decal_distance.is_some() {
        draw_decal(
            ctx,
            world_mat,
            w,
            h,
            true,
            col,
            None,
            ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)),
            None,
            state,
        );
        return;
    }
    let scaled = scale_axes(world_mat, w * 0.5, h * 0.5, 1.0);
    let _ = prim(
        ctx,
        &scaled,
        MODE_TRIANGLES,
        CULL_NONE,
        unit_ellipse_positions(),
        Some(&ELLIPSE_TRI_INDICES),
        None,
        None,
        col,
        None,
        None,
        state,
    );
}

pub fn ellib(ctx: &mut DrawContext, world_mat: &Mat4, w: f32, h: f32, col: i32, state: DrawState) {
    static EDGES: OnceLock<Vec<BorderEdge>> = OnceLock::new();

    let scaled = scale_axes(world_mat, w * 0.5, h * 0.5, 1.0);
    let edges = EDGES.get_or_init(|| border_edges(&ELLIPSE_TRI_INDICES, &ELLIPSE_EDGE_INDICES));
    draw_border(ctx, &scaled, unit_ellipse_positions(), edges, col, state);
}

fn primitive_normals(g: &Primitive) -> Option<&[f32]> {
    if g.normals.is_empty() {
        None
    } else {
        Some(g.normals.as_slice())
    }
}

fn primitive_uvs(g: &Primitive) -> Option<&[f32]> {
    if g.uvs.is_empty() {
        None
    } else {
        Some(g.uvs.as_slice())
    }
}

pub fn box_solid(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    size: &Vec3,
    col_flat: i32,
    col_image: Option<&RcImage>,
    colkey: Option<i32>,
    state: DrawState,
) {
    let scaled = scale_axes(world_mat, size.x, size.y, size.z);
    let g = if col_image.is_some() {
        primitive::unit_box_textured()
    } else {
        primitive::unit_box_solid()
    };
    let uvs = if col_image.is_some() {
        primitive_uvs(g)
    } else {
        None
    };

    let _ = prim(
        ctx,
        &scaled,
        g.mode,
        g.cull,
        g.positions.as_slice(),
        Some(g.indices.as_slice()),
        primitive_normals(g),
        uvs,
        col_flat,
        col_image,
        colkey,
        state,
    );
}

pub fn boxb(ctx: &mut DrawContext, world_mat: &Mat4, size: &Vec3, col: i32, state: DrawState) {
    static EDGES: OnceLock<Vec<BorderEdge>> = OnceLock::new();

    let scaled = scale_axes(world_mat, size.x, size.y, size.z);
    let g = primitive::unit_box_solid();
    let edges = EDGES.get_or_init(|| border_edges(&g.indices, &primitive::BOX_EDGE_INDICES));
    draw_border(ctx, &scaled, &g.positions, edges, col, state);
}

// Cached unit geometry
// Scaling the world matrix reuses cached unit geometry without allocating
// vertex arrays for each draw.

// Unit rectangle winding matches the plane primitive.
const UNIT_RECT_POSITIONS: [f32; 12] = [
    -1.0, 1.0, 0.0, // top-left
    1.0, 1.0, 0.0, // top-right
    -1.0, -1.0, 0.0, // bottom-left
    1.0, -1.0, 0.0, // bottom-right
];
const RECT_TRI_INDICES: [i32; 6] = [0, 1, 2, 1, 3, 2];
const RECT_EDGE_INDICES: [i32; 8] = [0, 1, 1, 3, 3, 2, 2, 0];

// Enough segments for smooth ellipses at SD resolution.
const ELLIPSE_SEGMENTS: usize = 24;
// Vertex 0 is the center; vertices 1..=ELLIPSE_SEGMENTS form the perimeter.
const ELLIPSE_TRI_INDICES: [i32; ELLIPSE_SEGMENTS * 3] = [
    0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5, 0, 5, 6, 0, 6, 7, 0, 7, 8, 0, 8, 9, 0, 9, 10, 0, 10, 11, 0,
    11, 12, 0, 12, 13, 0, 13, 14, 0, 14, 15, 0, 15, 16, 0, 16, 17, 0, 17, 18, 0, 18, 19, 0, 19, 20,
    0, 20, 21, 0, 21, 22, 0, 22, 23, 0, 23, 24, 0, 24, 1,
];
const ELLIPSE_EDGE_INDICES: [i32; ELLIPSE_SEGMENTS * 2] = [
    1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13, 14, 14, 15,
    15, 16, 16, 17, 17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 22, 23, 23, 24, 24, 1,
];

fn unit_ellipse_positions() -> &'static [f32; (ELLIPSE_SEGMENTS + 1) * 3] {
    static POSITIONS: OnceLock<[f32; (ELLIPSE_SEGMENTS + 1) * 3]> = OnceLock::new();
    POSITIONS.get_or_init(|| {
        let mut p = [0.0_f32; (ELLIPSE_SEGMENTS + 1) * 3];
        for i in 0..ELLIPSE_SEGMENTS {
            let theta = 2.0 * std::f32::consts::PI * (i as f32) / (ELLIPSE_SEGMENTS as f32);
            let base = (i + 1) * 3;
            p[base] = theta.cos();
            p[base + 1] = theta.sin();
        }
        p
    })
}

// Scale the linear part while preserving translation.
fn scale_axes(world_mat: &Mat4, sx: f32, sy: f32, sz: f32) -> Mat4 {
    let mut out = *world_mat;
    for row in &mut out.data[..3] {
        row[0] *= sx;
        row[1] *= sy;
        row[2] *= sz;
    }
    out
}

// Translate in local coordinates while preserving the linear part.
fn translate_local(world_mat: &Mat4, local: &Vec3) -> Mat4 {
    let translated = world_mat.mul_vec_value(local);
    let mut out = *world_mat;
    out.data[0][3] = translated.x;
    out.data[1][3] = translated.y;
    out.data[2][3] = translated.z;
    out
}

pub fn sphere(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    local: &Vec3,
    r: f32,
    col_flat: i32,
    col_image: Option<&RcImage>,
    colkey: Option<i32>,
    state: DrawState,
) {
    let translated = translate_local(world_mat, local);
    let scaled = scale_axes(&translated, r, r, r);
    let g = if col_image.is_some() {
        primitive::unit_sphere_textured()
    } else {
        primitive::unit_sphere_solid()
    };
    let uvs = if col_image.is_some() {
        primitive_uvs(g)
    } else {
        None
    };

    let _ = prim(
        ctx,
        &scaled,
        g.mode,
        g.cull,
        g.positions.as_slice(),
        Some(g.indices.as_slice()),
        primitive_normals(g),
        uvs,
        col_flat,
        col_image,
        colkey,
        state,
    );
}

pub fn sphereb(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    local: &Vec3,
    r: f32,
    col: i32,
    state: DrawState,
) {
    static EDGES: OnceLock<Vec<BorderEdge>> = OnceLock::new();

    let translated = translate_local(world_mat, local);
    let scaled = scale_axes(&translated, r, r, r);
    let g = primitive::unit_sphere_wire();
    let edges =
        EDGES.get_or_init(|| border_edges(&primitive::unit_sphere_solid().indices, &g.indices));
    draw_border(ctx, &scaled, &g.positions, edges, col, state);
}

// circ / circb are screen-aligned: their projected geometry depends on
// the camera, so they bypass the world-space prim path and use the
// screen-space rasterizer directly with constant depth. Their centers still
// use the original node transform, independent of the camera-facing geometry.
pub fn circ(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    local: &Vec3,
    r: f32,
    col: i32,
    state: DrawState,
) {
    apply_draw_state(ctx, &state);
    let world = world_mat.mul_vec_value(local);
    let z_shift = depth_offset_shift(&ctx.camera, ctx.depth_offset);
    let camera = rc_ref!(&ctx.camera);

    let projected = screen_circle(
        &world,
        r,
        &ctx.vp,
        &ctx.clip_row,
        &camera,
        ctx.vp_x,
        ctx.vp_y,
        ctx.vp_w,
        ctx.vp_h,
    );
    if let Some((sx, sy, sr, sz)) = projected {
        let sz = project_offset(
            &world,
            &ctx.vp,
            &ctx.clip_row,
            ctx.vp_x,
            ctx.vp_y,
            ctx.vp_w,
            ctx.vp_h,
            &z_shift,
        )
        .map_or(sz, |p| p.2);

        let mut target_mut = rc_mut!(&ctx.target);
        let depth_w = ctx.depth_w;
        rasterize_circle_filled(
            &mut target_mut,
            ctx.depth.as_mut_slice(),
            depth_w,
            sx,
            sy,
            sr,
            sz,
            col as u8,
            col as u8,
            ctx.raster_clip,
            ctx.dither_alpha,
            ctx.depth_test,
            ctx.depth_write,
        );
    }
}

pub fn circb(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    local: &Vec3,
    r: f32,
    col: i32,
    state: DrawState,
) {
    apply_draw_state(ctx, &state);
    let world = world_mat.mul_vec_value(local);
    let z_shift = depth_offset_shift(&ctx.camera, ctx.depth_offset);
    let camera = rc_ref!(&ctx.camera);

    let projected = screen_circle(
        &world,
        r,
        &ctx.vp,
        &ctx.clip_row,
        &camera,
        ctx.vp_x,
        ctx.vp_y,
        ctx.vp_w,
        ctx.vp_h,
    );
    if let Some((sx, sy, sr, sz)) = projected {
        let sz = project_offset(
            &world,
            &ctx.vp,
            &ctx.clip_row,
            ctx.vp_x,
            ctx.vp_y,
            ctx.vp_w,
            ctx.vp_h,
            &z_shift,
        )
        .map_or(sz, |p| p.2);

        let mut target_mut = rc_mut!(&ctx.target);
        let depth_w = ctx.depth_w;
        rasterize_circle_border(
            &mut target_mut,
            ctx.depth.as_mut_slice(),
            depth_w,
            sx,
            sy,
            sr,
            sz,
            col as u8,
            col as u8,
            ctx.raster_clip,
            ctx.dither_alpha,
            ctx.depth_test,
            ctx.depth_write,
        );
    }
}

pub fn sprite(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    local: &Vec3,
    img: &RcImage,
    uvs: Uvs,
    w: f32,
    h: f32,
    colkey: Option<i32>,
    rotate: f32,
    state: DrawState,
) {
    let world = world_mat.mul_vec_value(local);
    let corners = {
        let camera = rc_ref!(&ctx.camera);
        sprite_corners(&world, w, h, rotate, &camera)
    };

    let positions = [
        corners[0].x,
        corners[0].y,
        corners[0].z,
        corners[1].x,
        corners[1].y,
        corners[1].z,
        corners[2].x,
        corners[2].y,
        corners[2].z,
        corners[3].x,
        corners[3].y,
        corners[3].z,
    ];
    let uv_array = [
        uvs.0 .0, uvs.0 .1, uvs.1 .0, uvs.1 .1, uvs.2 .0, uvs.2 .1, uvs.3 .0, uvs.3 .1,
    ];
    let indices = [0_i32, 1, 2, 1, 3, 2];
    let identity = Mat4::identity_value();

    // Corners already form a world-space billboard.
    // Camera-facing sprites have no meaningful lit normal and render unshaded.
    let mut sprite_state = state;
    sprite_state.billboard = BILLBOARD_OFF;
    sprite_state.shaded = false;
    let _ = prim(
        ctx,
        &identity,
        MODE_TRIANGLES,
        CULL_NONE,
        &positions,
        Some(&indices),
        None,
        Some(&uv_array),
        0,
        Some(img),
        colkey,
        sprite_state,
    );
}

pub fn plane(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    img: &RcImage,
    uvs: Uvs,
    w: f32,
    h: f32,
    colkey: Option<i32>,
    state: DrawState,
) {
    if ctx.decal_distance.is_some() {
        draw_decal(
            ctx,
            world_mat,
            w,
            h,
            false,
            0,
            Some(img),
            uvs,
            colkey,
            state,
        );
        return;
    }
    let scaled = scale_axes(world_mat, w * 0.5, h * 0.5, 1.0);
    let g = primitive::unit_plane();
    let uv_array = [
        uvs.0 .0, uvs.0 .1, uvs.1 .0, uvs.1 .1, uvs.2 .0, uvs.2 .1, uvs.3 .0, uvs.3 .1,
    ];
    let _ = prim(
        ctx,
        &scaled,
        g.mode,
        g.cull,
        g.positions.as_slice(),
        Some(g.indices.as_slice()),
        primitive_normals(g),
        Some(&uv_array),
        0,
        Some(img),
        colkey,
        state,
    );
}

fn measure_text(font: Option<&mut Font>, text: &str) -> (i64, i64) {
    let (text_w, line_height) = if let Some(font) = font {
        let mut max_w = 0;
        for line in text.split('\n') {
            let w = font.text_width(line);
            if w > max_w {
                max_w = w;
            }
        }

        let (line_height, _ascent) = font.line_metrics();
        (max_w, i64::from(line_height))
    } else {
        let max_chars = text
            .split('\n')
            .map(|line| {
                line.chars()
                    .filter(|c| (MIN_FONT_CODE..=MAX_FONT_CODE).contains(c))
                    .count()
            })
            .max()
            .unwrap_or(0);
        (
            max_chars as i64 * i64::from(FONT_WIDTH),
            i64::from(FONT_HEIGHT),
        )
    };

    let line_count = text.split('\n').count() as i64;
    (text_w, line_count * line_height)
}

fn for_each_builtin_text_pixel(
    font_canvas: &Canvas<Color>,
    text: &str,
    mut emit: impl FnMut(i64, i64),
) {
    let font_data = &font_canvas.data;
    let font_w = font_canvas.width() as usize;
    let mut cur_x = 0_i64;
    let mut cur_y = 0_i64;

    for c in text.chars() {
        if c == '\n' {
            cur_x = 0;
            cur_y += i64::from(FONT_HEIGHT);
            continue;
        }
        if !(MIN_FONT_CODE..=MAX_FONT_CODE).contains(&c) {
            continue;
        }

        let code = c as i32 - MIN_FONT_CODE as i32;
        let src_x = (code % NUM_FONT_COLS as i32) as usize * FONT_WIDTH as usize;
        let src_y = (code / NUM_FONT_COLS as i32) as usize * FONT_HEIGHT as usize;

        for fy in 0..FONT_HEIGHT as usize {
            for fx in 0..FONT_WIDTH as usize {
                let idx = (src_y + fy) * font_w + (src_x + fx);
                if font_data[idx] != 0 {
                    emit(cur_x + fx as i64, cur_y + fy as i64);
                }
            }
        }

        cur_x += i64::from(FONT_WIDTH);
    }
}

// Screen-sized glyphs center on the projected anchor and share its depth.
// Ancestor rotation and scale do not affect the camera-facing glyph layout.
pub fn text(
    ctx: &mut DrawContext,
    world_mat: &Mat4,
    pos: &Vec3,
    text_str: &str,
    col: i32,
    font: Option<&mut Font>,
    state: DrawState,
) {
    if text_str.is_empty() || state.dither_alpha <= 0.0 {
        return;
    }

    let world = world_mat.mul_vec_value(pos);
    let z_shift = depth_offset_shift(&ctx.camera, ctx.depth_offset);
    let projected = project_offset(
        &world,
        &ctx.vp,
        &ctx.clip_row,
        ctx.vp_x,
        ctx.vp_y,
        ctx.vp_w,
        ctx.vp_h,
        &z_shift,
    );
    let Some((sx_f, sy_f, sz)) = projected else {
        return;
    };

    let sx = sx_f.round() as i32;
    let sy = sy_f.round() as i32;
    let mut font = font;
    let (text_w, text_h) = measure_text(font.as_deref_mut(), text_str);
    if text_w == 0 || text_h == 0 {
        return;
    }
    let cx = i64::from(sx) - text_w / 2;
    let cy = i64::from(sy) - text_h / 2;

    let font_image;
    let borrowed;
    let copied_canvas;
    let font_canvas = if font.is_none() {
        font_image = crate::pyxel::font_image();
        if std::rc::Rc::ptr_eq(&font_image, &ctx.target) {
            copied_canvas = rc_ref!(&font_image).canvas.clone();
            Some(&copied_canvas)
        } else {
            borrowed = rc_ref!(&font_image);
            Some(&borrowed.canvas)
        }
    } else {
        None
    };

    let mut target_mut = rc_mut!(&ctx.target);
    let depth_w = ctx.depth_w;
    let depth = ctx.depth.as_mut_slice();
    let clip = ctx.raster_clip;
    let col = col as u8;

    let mut plot_pixel = |px: i64, py: i64| {
        let x = cx + px;
        let y = cy + py;
        if x < i64::from(clip.left)
            || x > i64::from(clip.right)
            || y < i64::from(clip.top)
            || y > i64::from(clip.bottom)
        {
            return;
        }

        write_pixel(
            &mut target_mut,
            depth,
            depth_w,
            x as i32,
            y as i32,
            sz,
            col,
            state.dither_alpha,
            state.depth_test,
            state.depth_write,
        );
    };

    if let Some(font) = font {
        font.for_each_pixel(0, 0, text_str, &mut plot_pixel);
    } else {
        for_each_builtin_text_pixel(font_canvas.unwrap(), text_str, &mut plot_pixel);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cube::camera::Camera;
    use crate::cube::raster::{camera_clip_row, compute_clip_rect, projection_matrix, view_matrix};

    fn draw_context_64(target: &RcImage, camera: &RcCamera, shaded: bool) -> DrawContext {
        let view = view_matrix(&rc_ref!(camera));
        let clip = compute_clip_rect(0.0, 0.0, 64.0, 64.0, 64, 64);
        DrawContext {
            frozen_styles: crate::cube::node::OutlineSnapshot::default(),
            target: target.clone(),
            vp: matmul(&projection_matrix(&rc_ref!(camera), 64.0, 64.0), &view),
            clip_row: camera_clip_row(&view),
            vp_x: 0.0,
            vp_y: 0.0,
            vp_w: 64.0,
            vp_h: 64.0,
            clip,
            raster_clip: clip,
            camera: camera.clone(),

            depth: vec![f32::INFINITY; 64 * 64],
            depth_w: 64,
            depth_h: 64,
            vertex_cache: Vec::new(),

            dither_alpha: 1.0,
            depth_test: true,
            depth_write: true,
            depth_offset: 0.0,
            decal_distance: None,
            shaded,
        }
    }

    #[test]
    fn test_decal_preserves_every_depth_sample() {
        let target = Image::new(64, 64);
        let camera = Camera::new();
        let mut ctx = draw_context_64(&target, &camera, false);
        let receiver = *rc_ref!(&Mat4::from_translation(&Vec3 {
            x: 0.0,
            y: 0.0,
            z: -5.0,
        }));
        rect(&mut ctx, &receiver, 2.0, 2.0, 3, DrawState::unshaded());
        let depth = ctx.depth.clone();

        ctx.decal_distance = Some(10.0);
        elli(
            &mut ctx,
            &Mat4::identity_value(),
            4.0,
            4.0,
            8,
            DrawState::unshaded(),
        );
        assert_eq!(ctx.depth, depth);
        assert_eq!(rc_ref!(&target).canvas.read_data(32, 32), 8);
        assert_eq!(rc_ref!(&target).canvas.read_data(0, 0), 0);
    }

    #[test]
    fn test_fixed_border_topology_matches_shape_boundaries() {
        // Open planar boundaries have one incident face per edge. Their
        // fill diagonals and ellipse fan spokes must not become borders.
        for (triangles, edges, count) in [
            (&[0, 1, 2][..], &[0, 1, 1, 2, 2, 0][..], 3),
            (&RECT_TRI_INDICES[..], &RECT_EDGE_INDICES[..], 4),
            (&ELLIPSE_TRI_INDICES[..], &ELLIPSE_EDGE_INDICES[..], 24),
        ] {
            let topology = border_edges(triangles, edges);
            assert_eq!(topology.len(), count);
            assert!(topology
                .iter()
                .all(|edge| edge.faces.iter().flatten().count() == 1));
        }

        let box_mesh = primitive::unit_box_solid();
        let sphere_mesh = primitive::unit_sphere_solid();
        for (mesh, edges, vertex_count, edge_count) in [
            (box_mesh, &primitive::BOX_EDGE_INDICES[..], 8, 12),
            (
                sphere_mesh,
                &primitive::unit_sphere_wire().indices[..],
                42,
                120,
            ),
        ] {
            let topology = border_edges(&mesh.indices, edges);
            assert_eq!(topology.len(), edge_count);
            let mut degree = vec![0; vertex_count];
            let mut unique_edges = std::collections::HashSet::new();
            for edge in topology {
                let [a, b] = edge.vertices;
                assert_ne!(a, b);
                assert!(unique_edges.insert((a.min(b), a.max(b))));
                degree[a] += 1;
                degree[b] += 1;
                let [Some(left), Some(right)] = edge.faces else {
                    panic!("closed solid edge needs two incident faces");
                };
                let orientation =
                    |face: [usize; 3]| (0..3).any(|i| face[i] == a && face[(i + 1) % 3] == b);
                // The two outward face windings traverse a shared edge in
                // opposite directions, preserving the front-face decision.
                assert_ne!(orientation(left), orientation(right));
            }
            if vertex_count == 8 {
                assert!(degree.iter().all(|&n| n == 3));
            } else {
                // Once-subdivided icosahedron: 12 original degree-5 vertices
                // and 30 edge-midpoint degree-6 vertices.
                assert_eq!(degree.iter().filter(|&&n| n == 5).count(), 12);
                assert_eq!(degree.iter().filter(|&&n| n == 6).count(), 30);
            }
        }
    }

    #[test]
    fn test_box_fill_and_outline_follow_one_projected_hull() {
        for shift in [0.25_f32, 0.75] {
            let camera = Camera::new();
            rc_mut!(&camera).ortho_size = Some(8.0);
            // The identity camera gives screen=(32+8*x, 32-8*y).
            // For local u/v/w in [-1,1], this affine box projects to
            // screen x=5+shift+2*u+w, y=4+shift-2*v-w.
            let placement = Mat4 {
                data: [
                    [0.25, 0.0, 0.125, (-27.0 + shift) / 8.0],
                    [0.0, 0.25, 0.125, (28.0 - shift) / 8.0],
                    [0.0, 0.0, 0.125, -4.0],
                    [0.0, 0.0, 0.0, 1.0],
                ],
            };
            let size = Vec3 {
                x: 2.0,
                y: 2.0,
                z: 2.0,
            };
            let hull = [
                (4.0, 1.0),
                (8.0, 1.0),
                (8.0, 5.0),
                (6.0, 7.0),
                (2.0, 7.0),
                (2.0, 3.0),
            ];
            let inside = |x: usize, y: usize| {
                let px = x as f64 + 0.5 - f64::from(shift);
                let py = y as f64 + 0.5 - f64::from(shift);
                (0..hull.len()).all(|i| {
                    let (ax, ay) = hull[i];
                    let (bx, by) = hull[(i + 1) % hull.len()];
                    (bx - ax) * (py - ay) - (by - ay) * (px - ax) > 0.0
                })
            };

            let fill_target = Image::new(64, 64);
            rc_mut!(&fill_target).clear(2);
            let mut fill_ctx = draw_context_64(&fill_target, &camera, false);
            box_solid(
                &mut fill_ctx,
                &placement,
                &size,
                3,
                None,
                None,
                DrawState::unshaded(),
            );

            for y in 0..64 {
                for x in 0..64 {
                    // Quarter-pixel shifts keep every pixel center off the hull
                    // boundary. This is a polygon oracle, not a captured image.
                    assert_eq!(
                        rc_ref!(&fill_target).canvas.read_data(x, y),
                        if inside(x, y) { 3 } else { 2 },
                        "shift={shift} fill ({x},{y})"
                    );
                }
            }

            let mut previous = None;
            for outline_first in [false, true] {
                let target = Image::new(64, 64);
                rc_mut!(&target).clear(2);
                let mut ctx = draw_context_64(&target, &camera, false);
                for outline in [outline_first, !outline_first] {
                    if outline {
                        boxb(&mut ctx, &placement, &size, 7, DrawState::unshaded());
                    } else {
                        box_solid(
                            &mut ctx,
                            &placement,
                            &size,
                            3,
                            None,
                            None,
                            DrawState::unshaded(),
                        );
                    }
                }

                let image = rc_ref!(&target);
                // A filled convex box and its touching outline occupy a single
                // interval in every row and column, including outside edge pixels.
                for transpose in [false, true] {
                    for line in 0..64 {
                        let pixel = |i| {
                            if transpose {
                                image.canvas.read_data(line, i)
                            } else {
                                image.canvas.read_data(i, line)
                            }
                        };
                        let mut occupied = (0..64).filter(|&i| pixel(i) != 2);
                        if let (Some(first), Some(last)) = (occupied.next(), occupied.next_back()) {
                            assert!((first..=last).all(|i| pixel(i) != 2),
                            "shift={shift} outline_first={outline_first} gap axis={transpose} line={line}");
                        }
                    }
                }

                for y in 0..64 {
                    for x in 0..64 {
                        let color = image.canvas.read_data(x, y);
                        if inside(x, y) {
                            assert_ne!(
                                color, 2,
                                "shift={shift} outline_first={outline_first} hole ({x},{y})"
                            );
                        }
                        if color == 7 {
                            // A one-pixel border can touch the polygon externally;
                            // a complete blank pixel strip between it and the fill
                            // would put it farther than one Chebyshev pixel away.
                            let adjacent = (y.saturating_sub(1)..=(y + 1).min(63)).any(|ny| {
                                (x.saturating_sub(1)..=(x + 1).min(63)).any(|nx| inside(nx, ny))
                            });
                            assert!(adjacent, "shift={shift} detached border ({x},{y})");
                        }
                    }
                }

                // Every silhouette edge has a visible witness near its midpoint.
                for (x, y) in [
                    (6.0, 1.0),
                    (8.0, 3.0),
                    (7.0, 6.0),
                    (4.0, 7.0),
                    (2.0, 5.0),
                    (3.0, 2.0),
                ] {
                    let x = (x + shift).floor() as usize;
                    let y = (y + shift).floor() as usize;
                    assert!(
                        (y - 1..=y + 1).any(|ny| {
                            (x - 1..=x + 1).any(|nx| image.canvas.read_data(nx, ny) == 7)
                        }),
                        "shift={shift} missing silhouette edge near ({x},{y})"
                    );
                }

                if let Some(ref expected) = previous {
                    assert_eq!(&image.canvas.data, expected, "shift={shift} drawing order");
                } else {
                    previous = Some(image.canvas.data.clone());
                }
            }
        }
    }

    fn sampler_test_image() -> RcImage {
        let image = Image::new(2, 2);
        let mut image_ref = rc_mut!(&image);
        image_ref.canvas.write_data(0, 0, 1);
        image_ref.canvas.write_data(1, 0, 2);
        image_ref.canvas.write_data(0, 1, 3);
        image_ref.canvas.write_data(1, 1, 4);
        drop(image_ref);
        image
    }

    #[test]
    fn test_image_sampler_truncates_and_clamps_uvs() {
        let image = sampler_test_image();
        let image_ref = rc_ref!(&image);
        let sample = make_image_sampler(&image_ref, None);

        assert_eq!(sample(-0.25, 0.1, 0, 0), Some(1));
        assert_eq!(sample(0.49, 0.49, 0, 0), Some(1));
        assert_eq!(sample(0.5, 0.1, 0, 0), Some(2));
        assert_eq!(sample(0.1, 0.5, 0, 0), Some(3));
        assert_eq!(sample(1.25, 1.25, 0, 0), Some(4));
    }

    #[test]
    fn test_shaded_sampler_uses_same_uv_clamping() {
        let image = sampler_test_image();
        let shading = Shading::new(&[0; 5]);
        for color in 0..5 {
            rc_mut!(&shading).set(color, 0, (color as i32 + 10, color as i32 + 10));
        }
        let image_ref = rc_ref!(&image);
        let shading_ref = rc_ref!(&shading);
        let sample = make_shaded_sampler(&image_ref, &shading_ref, 0, None);

        assert_eq!(sample(-0.25, 0.1, 0, 0), Some(11));
        assert_eq!(sample(0.5, 0.1, 0, 0), Some(12));
        assert_eq!(sample(0.1, 0.5, 0, 0), Some(13));
        assert_eq!(sample(1.25, 1.25, 0, 0), Some(14));
    }

    #[test]
    fn test_custom_text_centers_and_clips_wide_glyph_offsets() {
        let path = std::env::temp_dir().join(format!(
            "pyxel_cube_text_wide_offsets_{}.bdf",
            std::process::id()
        ));
        let camera = Camera::new();
        rc_mut!(&camera).ortho_size = Some(4.0);

        for (anchor_x, font_x, glyph_x, visible) in [
            (0.0, 0, 1, true),
            (-2_147_483_520.0, 2_147_483_523, 2_147_483_523, true),
            (1.0, i32::MAX, i32::MAX, false),
        ] {
            std::fs::write(
                &path,
                format!(
                    "FONTBOUNDINGBOX 2 2 {font_x} 0\nSTARTCHAR A\nENCODING 65\nDWIDTH 2 0\nBBX 1 1 {glyph_x} 0\nBITMAP\n80\nENDCHAR\n"
                ),
            )
            .unwrap();
            let font = Font::new(path.to_str().unwrap(), None).unwrap();
            std::fs::remove_file(&path).unwrap();

            let target = Image::new(4, 4);
            let view = view_matrix(&rc_ref!(&camera));
            let mut ctx = DrawContext {
                vp: matmul(&projection_matrix(&rc_ref!(&camera), 4.0, 4.0), &view),
                vp_w: 4.0,
                vp_h: 4.0,
                clip: compute_clip_rect(0.0, 0.0, 4.0, 4.0, 4, 4),

                depth: vec![f32::INFINITY; 16],
                depth_w: 4,
                depth_h: 4,
                ..draw_context_64(&target, &camera, false)
            };

            text(
                &mut ctx,
                &Mat4::identity_value(),
                &Vec3 {
                    x: anchor_x,
                    y: 0.0,
                    z: -2.0,
                },
                "A",
                7,
                Some(&mut rc_mut!(&font)),
                DrawState::unshaded(),
            );

            // A large bearing can cancel the projected anchor before viewport clipping.
            let mut expected = [0; 16];
            if visible {
                expected[10] = 7;
            }
            assert_eq!(rc_ref!(&target).canvas.data, expected);
            for (i, depth) in ctx.depth.iter().enumerate() {
                assert_eq!(depth.is_finite(), visible && i == 10);
            }
        }
    }

    #[test]
    fn test_custom_text_centers_large_advance_and_line_height() {
        let path = std::env::temp_dir().join(format!(
            "pyxel_cube_text_wide_metrics_{}.bdf",
            std::process::id()
        ));
        let camera = Camera::new();
        rc_mut!(&camera).ortho_size = Some(4.0);

        for (text_str, advance, height, font_x, glyph_x, expected_y) in [
            ("AA", 2_000_000_000, 2, 2_000_000_000, 2_000_000_000, 2),
            ("A\nA", 2, 2_000_000_000, 0, 1, 1),
        ] {
            std::fs::write(
                &path,
                format!(
                    "FONTBOUNDINGBOX 2 {height} {font_x} 0\nSTARTCHAR A\nENCODING 65\nDWIDTH {advance} 0\nBBX 1 1 {glyph_x} 0\nBITMAP\n80\nENDCHAR\n"
                ),
            )
            .unwrap();
            let font = Font::new(path.to_str().unwrap(), None).unwrap();
            std::fs::remove_file(&path).unwrap();

            let target = Image::new(4, 4);
            let view = view_matrix(&rc_ref!(&camera));
            let mut ctx = DrawContext {
                vp: matmul(&projection_matrix(&rc_ref!(&camera), 4.0, 4.0), &view),
                vp_w: 4.0,
                vp_h: 4.0,
                clip: compute_clip_rect(0.0, 0.0, 4.0, 4.0, 4, 4),

                depth: vec![f32::INFINITY; 16],
                depth_w: 4,
                depth_h: 4,
                ..draw_context_64(&target, &camera, false)
            };

            text(
                &mut ctx,
                &Mat4::identity_value(),
                &Vec3 {
                    x: 0.0,
                    y: 0.0,
                    z: -2.0,
                },
                text_str,
                7,
                Some(&mut rc_mut!(&font)),
                DrawState::unshaded(),
            );

            // The first glyph remains visible after centering a four-billion-pixel extent.
            let mut expected = [0; 16];
            expected[expected_y * 4 + 2] = 7;
            assert_eq!(rc_ref!(&target).canvas.data, expected);
            for (i, depth) in ctx.depth.iter().enumerate() {
                assert_eq!(depth.is_finite(), i == expected_y * 4 + 2);
            }
        }
    }

    #[test]
    fn test_self_textured_plane_preserves_source_across_triangles() {
        let original = Image::new(64, 64);
        for y in 0..64 {
            for x in 0..64 {
                rc_mut!(&original)
                    .canvas
                    .write_data(x, y, ((x / 8 + y / 8) % 16) as u8);
            }
        }

        let camera = Camera::new();
        rc_mut!(&camera).ortho_size = Some(4.0);
        let mut world = Mat4::identity_value();
        world.data[2][3] = -2.0;

        let shading = Shading::new(&[0; 16]);
        for color in 0..16 {
            for level in 0..crate::cube::shading::LEVEL_COUNT {
                rc_mut!(&shading).set(
                    color,
                    level,
                    ((color as i32 + 1) % 16, (color as i32 + 1) % 16),
                );
            }
        }
        let shading_ref = rc_ref!(&shading);

        for shaded in [false, true] {
            for colkey in [None, Some(0)] {
                let target = new_rc_type!(rc_ref!(&original).clone());
                let expected = new_rc_type!(rc_ref!(&original).clone());
                let mut ctx = draw_context_64(&target, &camera, shaded);
                let mut expected_ctx = draw_context_64(&expected, &camera, shaded);
                let mut state = DrawState::unshaded();
                state.shaded = shaded;
                state.shading = Some(&shading_ref);
                let uvs = ((1.0, 1.0), (0.0, 1.0), (1.0, 0.0), (0.0, 0.0));

                plane(
                    &mut expected_ctx,
                    &world,
                    &original,
                    uvs,
                    4.0,
                    4.0,
                    colkey,
                    state,
                );
                plane(&mut ctx, &world, &target, uvs, 4.0, 4.0, colkey, state);
                assert_eq!(rc_ref!(&target).canvas.data, rc_ref!(&expected).canvas.data);
                assert_ne!(rc_ref!(&target).canvas.data, rc_ref!(&original).canvas.data);
            }
        }
    }

    #[test]
    fn test_prim_topology_errors_name_the_invalid_input() {
        let target = Image::new(64, 64);
        let camera = Camera::new();
        let mut ctx = draw_context_64(&target, &camera, false);
        let state = DrawState::unshaded();
        let identity = Mat4::identity_value();
        let cases = [
            (
                MODE_TRIANGLES,
                &[0.0; 9][..],
                Some(&[0, 1][..]),
                "indices length must be a multiple of 3 for MODE_TRIANGLES",
            ),
            (
                MODE_TRIANGLES,
                &[0.0; 6][..],
                None,
                "positions vertex count must be a multiple of 3 for MODE_TRIANGLES",
            ),
            (
                MODE_LINES,
                &[0.0; 6][..],
                Some(&[0][..]),
                "indices length must be a multiple of 2 for MODE_LINES",
            ),
            (
                MODE_LINES,
                &[0.0; 9][..],
                None,
                "positions vertex count must be a multiple of 2 for MODE_LINES",
            ),
        ];

        for (mode, positions, indices, expected) in cases {
            let result = prim(
                &mut ctx, &identity, mode, CULL_NONE, positions, indices, None, None, 7, None,
                None, state,
            );
            assert_eq!(result, Err(expected));
        }
    }

    #[test]
    fn test_border_face_orientation_preserves_thin_triangles() {
        let target = Image::new(64, 64);
        let camera = Camera::new();
        let mut ctx = draw_context_64(&target, &camera, false);
        let thin = [
            (21.542564, 10.4574375, 0.25),
            (10.4574375, 21.542562, 0.25),
            (12.5, 19.5, 0.25),
        ];
        let ordinary = [(4.0, 4.0, 0.25), (28.0, 4.0, 0.25), (4.0, 28.0, 0.25)];
        for points in [thin, ordinary] {
            for reverse in [false, true] {
                let mut points = points;
                if reverse {
                    points.swap(1, 2);
                }
                ctx.vertex_cache = points
                    .into_iter()
                    .map(|point| {
                        (
                            Vec3 {
                                x: 0.0,
                                y: 0.0,
                                z: 0.0,
                            },
                            Some(point),
                        )
                    })
                    .collect();
                let (_, front) = border_face_plane(
                    &ctx,
                    [0, 1, 2],
                    &Vec3 {
                        x: 0.0,
                        y: 0.0,
                        z: 0.0,
                    },
                )
                .unwrap();
                assert_eq!(front, reverse);
            }
        }
        ctx.vertex_cache = [(4.0, 4.0, 0.25), (16.0, 16.0, 0.25), (28.0, 28.0, 0.25)]
            .into_iter()
            .map(|point| {
                (
                    Vec3 {
                        x: 0.0,
                        y: 0.0,
                        z: 0.0,
                    },
                    Some(point),
                )
            })
            .collect();
        assert!(border_face_plane(
            &ctx,
            [0, 1, 2],
            &Vec3 {
                x: 0.0,
                y: 0.0,
                z: 0.0,
            }
        )
        .is_none());
    }

    #[test]
    fn test_signed_screen_area_degenerate_zero() {
        let area = signed_screen_area((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0));
        assert_eq!(area, 0.0);
    }

    #[test]
    fn test_should_cull_back_skips_back_face() {
        assert!(should_cull(1.0, CULL_BACK));
        assert!(should_cull(0.0, CULL_BACK));
        assert!(!should_cull(-1.0, CULL_BACK));
    }

    #[test]
    fn test_should_cull_front_skips_front_face() {
        assert!(should_cull(-1.0, CULL_FRONT));
        assert!(should_cull(0.0, CULL_FRONT));
        assert!(!should_cull(1.0, CULL_FRONT));
    }

    #[test]
    fn test_should_cull_none_keeps_all_area_signs() {
        assert!(!should_cull(1.0, CULL_NONE));
        assert!(!should_cull(-1.0, CULL_NONE));
        assert!(!should_cull(0.0, CULL_NONE));
    }

    fn near_clip_test_row() -> [f32; 4] {
        [0.0, 0.0, -1.0, 0.0]
    }

    fn clip_vertex(x: f32, y: f32, z: f32, u: f32, v: f32) -> ClipVertex {
        ClipVertex {
            world: Vec3 { x, y, z },
            uv: (u, v),
        }
    }

    // Allow for f32 rounding when interpolating onto the near plane.
    fn assert_clip_vertices_inside(vertices: &ClippedTriangle, clip_row: &[f32; 4]) {
        for (i, vertex) in vertices.vertices[..vertices.len].iter().enumerate() {
            let front = clip_front(&vertex.world, clip_row);
            assert!(front >= 0.1 - 1e-6, "vertex {i} front={front}");
        }
    }

    #[test]
    fn test_near_clipping_preserves_small_plane_offset_between_large_distances() {
        let from = clip_vertex(-1.0, 0.0, 2e38, -2e38, 0.0);
        let to = clip_vertex(1.0, 0.0, -2e38, 2e38, 0.0);
        for near in [1.0, 1e38] {
            let actual = clip_edge_to_near(from, to, -2e38, 2e38, near);
            assert_eq!(actual.world.z, -near);
            assert_eq!(actual.uv.0, near);
            assert_eq!(actual.world.y, 0.0);
            assert_eq!(actual.uv.1, 0.0);
            let expected_x = (f64::from(near) / f64::from(2e38_f32)) as f32;
            assert_eq!(actual.world.x, expected_x);

            let vertices = [from, to, clip_vertex(0.0, 1.0, -2e38, 0.0, 1.0)];
            let clipped = clip_triangle_to_near(vertices, &near_clip_test_row(), near);
            assert_eq!(clipped.len, 4);
            assert!(clipped.vertices[..clipped.len]
                .iter()
                .all(|v| v.world.z <= -near));
        }

        let from = clip_vertex(-1.0, 0.0, 1e10, -1e10, 0.0);
        let to = clip_vertex(1.0, 0.0, -1e10, 1e10, 0.0);
        let actual = clip_edge_to_near(from, to, -1e10, 1e10, 1.0);
        assert_eq!(actual.world.z, -1.0);
        assert_eq!(actual.uv.0, 1.0);
    }

    #[test]
    fn test_near_clipping_preserves_finite_large_world_and_uv_midpoint() {
        let vertices = [
            clip_vertex(-2e38, 0.0, 1.0, -2e38, 0.0),
            clip_vertex(2e38, 0.0, -3.0, 2e38, 0.0),
            clip_vertex(0.0, 1.0, -3.0, 0.0, 1.0),
        ];
        let clipped = clip_triangle_to_near(vertices, &near_clip_test_row(), 1.0);
        assert_eq!(clipped.len, 4);
        for vertex in &clipped.vertices[..clipped.len] {
            assert!(vertex.world.is_finite());
            assert!(vertex.uv.0.is_finite() && vertex.uv.1.is_finite());
        }
        assert!(clipped.vertices[..clipped.len].iter().any(|vertex| {
            vertex.world
                == Vec3 {
                    x: 0.0,
                    y: 0.0,
                    z: -1.0,
                }
                && vertex.uv == (0.0, 0.0)
        }));
    }

    #[test]
    fn test_clip_triangle_to_near_keeps_all_inside_vertices() {
        let clip_row = near_clip_test_row();
        let vertices = [
            clip_vertex(-1.0, -1.0, -1.0, 0.0, 0.0),
            clip_vertex(1.0, -1.0, -1.0, 1.0, 0.0),
            clip_vertex(0.0, 1.0, -1.0, 0.5, 1.0),
        ];

        let clipped = clip_triangle_to_near(vertices, &clip_row, 0.1);
        assert_eq!(clipped.len, 3);
        for (actual, expected) in clipped.vertices.iter().zip(vertices) {
            assert_eq!(actual.world, expected.world);
            assert_eq!(actual.uv, expected.uv);
        }
    }

    #[test]
    fn test_clip_triangle_to_near_rejects_all_behind_vertices() {
        let clip_row = near_clip_test_row();
        let vertices = [
            clip_vertex(-1.0, -1.0, 1.0, 0.0, 0.0),
            clip_vertex(1.0, -1.0, 1.0, 1.0, 0.0),
            clip_vertex(0.0, 1.0, 1.0, 0.5, 1.0),
        ];

        let clipped = clip_triangle_to_near(vertices, &clip_row, 0.1);
        assert_eq!(clipped.len, 0);
    }

    #[test]
    fn test_clip_triangle_to_near_one_vertex_behind_returns_quad() {
        let clip_row = near_clip_test_row();
        let vertices = [
            clip_vertex(-1.0, -1.0, -1.0, 0.0, 0.0),
            clip_vertex(1.0, -1.0, -1.0, 1.0, 0.0),
            clip_vertex(0.0, 1.0, 1.0, 0.5, 1.0),
        ];

        let clipped = clip_triangle_to_near(vertices, &clip_row, 0.1);
        assert_eq!(clipped.len, 4);
        assert_clip_vertices_inside(&clipped, &clip_row);
    }

    #[test]
    fn test_clip_triangle_to_near_two_vertices_behind_returns_triangle() {
        let clip_row = near_clip_test_row();
        let vertices = [
            clip_vertex(-1.0, -1.0, -1.0, 0.0, 0.0),
            clip_vertex(1.0, -1.0, 1.0, 1.0, 0.0),
            clip_vertex(0.0, 1.0, 1.0, 0.5, 1.0),
        ];

        let clipped = clip_triangle_to_near(vertices, &clip_row, 0.1);
        assert_eq!(clipped.len, 3);
        assert_clip_vertices_inside(&clipped, &clip_row);
    }

    #[test]
    fn test_depth_offset_negative_moves_toward_camera() {
        let camera = Camera::new();
        let v = view_matrix(&rc_ref!(&camera));
        let p = projection_matrix(&rc_ref!(&camera), 256.0, 192.0);
        let vp = matmul(&p, &v);
        let clip_row = camera_clip_row(&v);
        // Off-axis point in front of the default (-Z looking) camera.
        let pos = Vec3 {
            x: 1.0,
            y: 0.5,
            z: -3.0,
        };
        let base = world_to_screen(&pos, &vp, &clip_row, 0.0, 0.0, 256.0, 192.0).unwrap();

        let near = depth_offset_shift(&camera, -0.5);
        let near_p = project_offset(&pos, &vp, &clip_row, 0.0, 0.0, 256.0, 192.0, &near).unwrap();
        assert_eq!(near_p.0, base.0);
        assert_eq!(near_p.1, base.1);
        assert!(near_p.2 < base.2);

        let far = depth_offset_shift(&camera, 0.5);
        let far_p = project_offset(&pos, &vp, &clip_row, 0.0, 0.0, 256.0, 192.0, &far).unwrap();
        assert!(far_p.2 > base.2);
    }

    #[test]
    fn test_depth_offset_zero_is_identity() {
        let camera = Camera::new();
        let v = view_matrix(&rc_ref!(&camera));
        let p = projection_matrix(&rc_ref!(&camera), 256.0, 192.0);
        let vp = matmul(&p, &v);
        let clip_row = camera_clip_row(&v);
        let pos = Vec3 {
            x: 1.0,
            y: 0.5,
            z: -3.0,
        };
        let base = world_to_screen(&pos, &vp, &clip_row, 0.0, 0.0, 256.0, 192.0).unwrap();

        let zero = depth_offset_shift(&camera, 0.0);
        let same = project_offset(&pos, &vp, &clip_row, 0.0, 0.0, 256.0, 192.0, &zero).unwrap();
        assert_eq!(base, same);
    }

    #[test]
    fn test_line_clips_endpoint_behind_camera_instead_of_dropping() {
        let target = Image::new(64, 64);
        rc_mut!(&target).clear(2);
        let camera = Camera::new();
        let mut ctx = draw_context_64(&target, &camera, false);
        let state = DrawState::unshaded();
        let positions = [0.0, 0.0, -2.0, 0.5, 0.0, 1.0];

        prim(
            &mut ctx,
            &Mat4::identity_value(),
            MODE_LINES,
            CULL_NONE,
            &positions,
            None,
            None,
            None,
            7,
            None,
            None,
            state,
        )
        .unwrap();
        assert_eq!(rc_ref!(&target).pixel(32.0, 32.0), 7);
    }

    #[test]
    fn test_triangle_clips_vertex_behind_camera_instead_of_dropping() {
        let target = Image::new(64, 64);
        rc_mut!(&target).clear(2);
        let camera = Camera::new();
        let mut ctx = draw_context_64(&target, &camera, false);
        let state = DrawState::unshaded();
        let positions = [-2.0, -1.0, -2.0, 2.0, -1.0, -2.0, 0.0, 2.0, 1.0];

        prim(
            &mut ctx,
            &Mat4::identity_value(),
            MODE_TRIANGLES,
            CULL_NONE,
            &positions,
            None,
            None,
            None,
            7,
            None,
            None,
            state,
        )
        .unwrap();
        assert_eq!(rc_ref!(&target).pixel(32.0, 32.0), 7);
    }

    #[test]
    fn test_viewport_clipping_preserves_affine_depth_and_uvs() {
        let vertex = |x, y| ProjectedClipVertex {
            screen: (x, y, x / 2_000_000.0),
            uv: (0.5 + x / 2_000_000.0, 0.5 + y / 2_000_000.0),
        };
        let vertices = [
            vertex(-1_000_000.0, -1_000_000.0),
            vertex(1_000_000.0, -1_000_000.0),
            vertex(0.0, 1_000_000.0),
        ];
        let clip = compute_clip_rect(0.0, 0.0, 64.0, 64.0, 64, 64);

        for triangle in [vertices, [vertices[2], vertices[1], vertices[0]]] {
            let polygon = clip_projected_triangle(triangle, clip);
            assert_eq!(polygon.len, 4);
            for v in &polygon.vertices[..polygon.len] {
                assert!((0.0..=64.0).contains(&v.screen.0));
                assert!((0.0..=64.0).contains(&v.screen.1));
                let expected = vertex(v.screen.0, v.screen.1);
                assert!((v.screen.2 - expected.screen.2).abs() < 1e-7);
                assert!((v.uv.0 - expected.uv.0).abs() < 1e-7);
                assert!((v.uv.1 - expected.uv.1).abs() < 1e-7);
            }
        }
    }

    #[test]
    fn test_floor_crossing_camera_plane_keeps_coverage_and_depth() {
        // A large floor can extend behind an orbiting camera. Check its
        // visible interior against ray/plane intersections, independent of
        // triangle clipping and barycentric interpolation.
        let positions = [
            -112.0, 0.0, 128.0, 112.0, 0.0, 128.0, -112.0, 0.0, 14.0, 112.0, 0.0, 14.0,
        ];
        let texture = Image::new(2, 2);
        rc_mut!(&texture).clear(7);

        for textured in [false, true] {
            for near in [0.1, 2.0] {
                for yaw in 0..360 {
                    let angle = (yaw as f32).to_radians();
                    let eye = Vec3 {
                        x: 84.0 - 132.0 * angle.sin(),
                        y: 100.0,
                        z: 60.0 + 132.0 * angle.cos(),
                    };
                    let camera = Camera::new();
                    {
                        let mut cam = rc_mut!(&camera);
                        cam.near = near;
                        cam.far = 20000.0;
                        cam.transform = Mat4::look_at(
                            &eye,
                            &Vec3 {
                                x: 84.0,
                                y: 24.0,
                                z: 60.0,
                            },
                            &Vec3 {
                                x: 0.0,
                                y: 1.0,
                                z: 0.0,
                            },
                        );
                    }

                    let target = Image::new(64, 64);
                    rc_mut!(&target).clear(2);
                    let mut ctx = draw_context_64(&target, &camera, false);
                    prim(
                        &mut ctx,
                        &Mat4::identity_value(),
                        MODE_TRIANGLES,
                        CULL_BACK,
                        &positions,
                        Some(&[0, 1, 2, 1, 3, 2]),
                        None,
                        Some(&[0.0, 0.0, 1.0, 0.0, 0.0, 1.0, 1.0, 1.0]),
                        7,
                        textured.then_some(&texture),
                        None,
                        DrawState::unshaded(),
                    )
                    .unwrap();

                    let cam = rc_ref!(&camera);
                    let transform = rc_ref!(&cam.transform);
                    let tan_half_fov = (cam.fov.to_radians() * 0.5).tan();
                    for y in 0..64 {
                        for x in 0..64 {
                            let ray = transform.mul_dir_value(&Vec3 {
                                x: ((x as f32 + 0.5) / 32.0 - 1.0) * tan_half_fov,
                                y: (1.0 - (y as f32 + 0.5) / 32.0) * tan_half_fov,
                                z: -1.0,
                            });
                            let distance = -eye.y / ray.y;
                            let hit = Vec3 {
                                x: eye.x + ray.x * distance,
                                y: 0.0,
                                z: eye.z + ray.z * distance,
                            };
                            if distance < near
                                || distance > cam.far
                                || hit.x.abs() > 111.0
                                || !(15.0..127.0).contains(&hit.z)
                            {
                                continue;
                            }
                            let expected =
                                world_to_screen(&hit, &ctx.vp, &ctx.clip_row, 0.0, 0.0, 64.0, 64.0)
                                    .unwrap();
                            assert_eq!(rc_ref!(&target).pixel(x as f32, y as f32), 7,
                                       "missing floor at ({x}, {y}), yaw={yaw}, near={near}, textured={textured}");
                            assert!((ctx.depth[y * 64 + x] - expected.2).abs() < 0.0001,
                                    "incorrect depth at ({x}, {y}), yaw={yaw}, near={near}, textured={textured}: {} vs {}", ctx.depth[y * 64 + x], expected.2);
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn test_box_solid_culls_back_faces() {
        let target = Image::new(64, 64);
        rc_mut!(&target).clear(2);
        let camera = Camera::new();
        let mut ctx = draw_context_64(&target, &camera, false);

        box_solid(
            &mut ctx,
            &Mat4::identity_value(),
            &Vec3 {
                x: 4.0,
                y: 4.0,
                z: 4.0,
            },
            7,
            None,
            None,
            DrawState::unshaded(),
        );
        assert_eq!(rc_ref!(&target).pixel(32.0, 32.0), 2);
    }

    #[test]
    fn test_ortho_camera_clips_geometry_behind_camera() {
        // The orthographic w row is constant 1, so behind-camera clipping
        // must come from the camera clip row rather than clip-space w.
        let target = Image::new(64, 64);
        rc_mut!(&target).clear(2);
        let camera = Camera::new();
        rc_mut!(&camera).ortho_size = Some(10.0);
        let mut ctx = draw_context_64(&target, &camera, false);
        let state = DrawState::unshaded();

        let behind = [-2.0, -2.0, 2.0, 2.0, -2.0, 2.0, 0.0, 2.0, 2.0];
        prim(
            &mut ctx,
            &Mat4::identity_value(),
            MODE_TRIANGLES,
            CULL_NONE,
            &behind,
            None,
            None,
            None,
            7,
            None,
            None,
            state,
        )
        .unwrap();
        assert_eq!(rc_ref!(&target).pixel(32.0, 32.0), 2);

        let front = [-2.0, -2.0, -2.0, 2.0, -2.0, -2.0, 0.0, 2.0, -2.0];
        prim(
            &mut ctx,
            &Mat4::identity_value(),
            MODE_TRIANGLES,
            CULL_NONE,
            &front,
            None,
            None,
            None,
            7,
            None,
            None,
            state,
        )
        .unwrap();
        assert_eq!(rc_ref!(&target).pixel(32.0, 32.0), 7);
    }

    #[test]
    fn test_camera_facing_shapes_preserve_node_local_centers() {
        use crate::cube::node::Node;

        let parent = Node::new();
        rc_mut!(&parent).transform = Mat4::from_rows([
            [0.0, -1.0, 0.0, 3.0],
            [2.0, 0.0, 0.0, -1.0],
            [0.0, 0.0, 1.0, -16.0],
            [0.0, 0.0, 0.0, 1.0],
        ]);
        let child = Node::new();
        rc_mut!(&child).transform = Mat4::from_rows([
            [0.0, 0.0, 1.0, 1.0],
            [0.0, 1.0, 0.0, 2.0],
            [-1.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]);
        Node::add_child(&parent, &child);
        let local = Vec3 {
            x: 4.0,
            y: 2.0,
            z: 1.0,
        };
        let texture = Image::new(1, 1);
        rc_mut!(&texture).clear(7);

        // Centers include the parent's scaled Z rotation and the child's Y rotation.
        let cases = [
            (
                &parent,
                Vec3 {
                    x: 1.0,
                    y: 7.0,
                    z: -15.0,
                },
            ),
            (
                &child,
                Vec3 {
                    x: -1.0,
                    y: 3.0,
                    z: -20.0,
                },
            ),
        ];

        for (node, center) in cases {
            let world = Node::world_transform_value(node);
            let expected = *rc_ref!(&Mat4::from_translation(&center));
            for ortho_size in [None, Some(32.0)] {
                for camera_angle in 0..3 {
                    let camera = Camera::new();
                    rc_mut!(&camera).ortho_size = ortho_size;
                    if camera_angle == 1 {
                        rc_mut!(&camera).transform = Mat4::from_rows([
                            [0.0, -1.0, 0.0, 0.0],
                            [1.0, 0.0, 0.0, 0.0],
                            [0.0, 0.0, 1.0, 0.0],
                            [0.0, 0.0, 0.0, 1.0],
                        ]);
                    } else if camera_angle == 2 {
                        rc_mut!(&camera).transform = Mat4::look_at(
                            &Vec3 {
                                x: 8.0,
                                y: 4.0,
                                z: 8.0,
                            },
                            &Vec3 {
                                x: 0.0,
                                y: 0.0,
                                z: -16.0,
                            },
                            &Vec3 {
                                x: 0.0,
                                y: 1.0,
                                z: 0.0,
                            },
                        );
                    }

                    for shape in ["pset", "circ", "circb", "sprite"] {
                        let render = |matrix: &Mat4, pos: &Vec3| {
                            let target = Image::new(64, 64);
                            let mut ctx = draw_context_64(&target, &camera, false);
                            let mut state = DrawState::unshaded();
                            match shape {
                                "pset" => pset(&mut ctx, matrix, pos, 7, state),
                                "circ" | "circb" => {
                                    state.billboard = BILLBOARD_ON;
                                    if shape == "circ" {
                                        circ(&mut ctx, matrix, pos, 1.0, 7, state);
                                    } else {
                                        circb(&mut ctx, matrix, pos, 1.0, 7, state);
                                    }
                                }
                                _ => sprite(
                                    &mut ctx,
                                    matrix,
                                    pos,
                                    &texture,
                                    ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)),
                                    2.0,
                                    2.0,
                                    None,
                                    0.0,
                                    state,
                                ),
                            }
                            let pixels = rc_ref!(&target).canvas.data.clone();
                            pixels
                        };

                        let actual = render(&world, &local);
                        let expected = render(
                            &expected,
                            &Vec3 {
                                x: 0.0,
                                y: 0.0,
                                z: 0.0,
                            },
                        );
                        assert!(expected.contains(&7), "{shape} must be visible");
                        assert_eq!(
                            actual, expected,
                            "{shape}, ortho={ortho_size:?}, camera_angle={camera_angle}"
                        );
                    }
                }
            }
        }
    }

    #[test]
    fn test_billboard_preserves_extreme_finite_nonnegative_column_lengths() {
        let target = Image::new(64, 64);
        let camera = Camera::new();
        let ctx = draw_context_64(&target, &camera, false);
        for scale in [1e-30, 2.0, 1e20] {
            let world = Mat4 {
                data: [
                    [scale, 0.0, 0.0, 1.0],
                    [0.0, scale, 0.0, 2.0],
                    [0.0, 0.0, -scale, 3.0],
                    [0.0, 0.0, 0.0, 1.0],
                ],
            };

            let actual = apply_billboard(&world, &ctx, BILLBOARD_ON);
            assert_eq!(
                actual.data,
                [
                    [scale, 0.0, 0.0, 1.0],
                    [0.0, scale, 0.0, 2.0],
                    [0.0, 0.0, scale, 3.0],
                    [0.0, 0.0, 0.0, 1.0],
                ]
            );
        }
    }

    #[test]
    fn test_billboard_preserves_finite_components_of_unrepresentable_column_length() {
        let camera = Camera::new();
        let d = 1.0 / 3.0_f32.sqrt();
        let s = 1.0 / 2.0_f32.sqrt();
        let q = 1.0 / 6.0_f32.sqrt();
        rc_mut!(&camera).transform = Mat4::from_rows([
            [d, -s, q, 0.0],
            [d, s, q, 0.0],
            [d, 0.0, -2.0 * q, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]);
        let target = Image::new(64, 64);
        let ctx = draw_context_64(&target, &camera, false);
        let world = Mat4 {
            data: [
                [2e38, 0.0, 0.0, 0.0],
                [2e38, 1.0, 0.0, 0.0],
                [2e38, 0.0, 1.0, -2.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
        };

        let actual = apply_billboard(&world, &ctx, BILLBOARD_ON);
        // The unit camera axis cancels sqrt(3), within f32 axis rounding.
        for row in &actual.data[..3] {
            assert!(row[0].is_finite());
            assert!((row[0] / 2e38 - 1.0).abs() <= 2.0 * f32::EPSILON);
        }
        assert_eq!(actual.data[2][3], -2.0);
    }

    #[test]
    fn test_face_normal_direction_survives_selected_product_underflow() {
        let world = Mat4 {
            data: [
                [0.01, 0.0, 0.0, 0.0],
                [0.0, 0.01, 0.0, 0.0],
                [0.0, 0.0, 0.01, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
        };
        let transform = FaceNormalTransform::new(&world);
        assert!(transform.wide_matrix.is_none());

        let actual = transform.transform(&Vec3 {
            x: 0.0,
            y: 0.0,
            z: 1e-42,
        });
        assert!(actual.is_finite());
        assert!(actual.z > 0.0);
        assert_eq!(
            face_shade_level(
                &Vec3 {
                    x: 0.0,
                    y: 0.0,
                    z: -1.0,
                },
                Some(&actual)
            ),
            7
        );
    }

    #[test]
    fn test_face_normal_direction_survives_selected_sum_overflow() {
        let a = 1.2e19_f32;
        let world = Mat4 {
            data: [
                [a, 0.0, 0.0, 0.0],
                [a, -a, 0.0, 0.0],
                [a, a, -a, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
        };
        let unit = 1.0 / 6.0_f32.sqrt();
        let normal = Vec3 {
            x: unit,
            y: unit,
            z: 2.0 * unit,
        };
        let transform = FaceNormalTransform::new(&world);
        assert!(transform.wide_matrix.is_none());

        let actual = transform.transform(&normal);
        assert!(actual.is_finite());
        // The transformed triangle edges (1, 2, 0) and (1, 0, 3) cross to (6, -3, -2).
        let expected = Vec3 {
            x: 6.0 / 7.0,
            y: -3.0 / 7.0,
            z: -2.0 / 7.0,
        };
        let length = actual.length_f64();
        for (component, expected) in [
            (actual.x, expected.x),
            (actual.y, expected.y),
            (actual.z, expected.z),
        ] {
            assert!((f64::from(component) / length - f64::from(expected)).abs() < 1.0e-6);
        }

        let light = Vec3 {
            x: -expected.x,
            y: -expected.y,
            z: -expected.z,
        };
        assert_eq!(face_shade_level(&light, Some(&actual)), 7);

        let ordinary = FaceNormalTransform::new(&Mat4 {
            data: [
                [2.0, 0.0, 0.0, 0.0],
                [2.0, -2.0, 0.0, 0.0],
                [2.0, 2.0, -2.0, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
        });
        assert_eq!(
            ordinary.transform(&normal),
            ordinary.matrix.mul_dir_value(&normal)
        );
    }

    #[test]
    fn test_shaded_stored_normals_track_transforms() {
        let shading_rc = Shading::new(&[0; 16]);
        rc_mut!(&shading_rc).direction = Vec3::new(0.0, 0.0, -1.0);
        for level in 0..crate::cube::shading::LEVEL_COUNT {
            rc_mut!(&shading_rc).set(7, level, (8 + level as i32, 8 + level as i32));
        }

        let geom = Primitive::new();
        {
            let mut g = rc_mut!(&geom);
            g.positions = vec![
                -2.0, 2.0, -2.0, 2.0, 2.0, 2.0, -2.0, -2.0, -2.0, 2.0, -2.0, 2.0,
            ];
            g.indices = vec![0, 2, 1, 1, 2, 3];
            g.cull = CULL_NONE;
            g.compute_normals();
        }
        let model_normals = rc_ref!(&geom).normals.clone();
        let positions = rc_ref!(&geom).positions.clone();
        let indices = rc_ref!(&geom).indices.clone();

        let render = |world: &Mat4, normals: Option<&[f32]>| -> Vec<u8> {
            let target = Image::new(64, 64);
            rc_mut!(&target).clear(2); // sentinel so an undrawn quad is detectable
            let camera = Camera::new();
            let mut ctx = draw_context_64(&target, &camera, true);
            let shading_ref = rc_ref!(&shading_rc);
            let state = DrawState {
                shaded: true,
                dither_alpha: 1.0,
                depth_test: true,
                depth_write: true,
                billboard: BILLBOARD_OFF,
                shading: Some(&shading_ref),
            };

            prim(
                &mut ctx,
                world,
                MODE_TRIANGLES,
                CULL_NONE,
                &positions,
                Some(&indices),
                normals,
                None,
                7,
                None,
                None,
                state,
            )
            .unwrap();
            let pixels = rc_ref!(&target).canvas.data.clone();
            pixels
        };

        let translation = Mat4::from_translation(&Vec3 {
            x: 0.0,
            y: 0.0,
            z: -8.0,
        });
        let cases = [
            (Mat4::identity(), 13),
            (
                Mat4::from_axis_angle(
                    &Vec3 {
                        x: 0.0,
                        y: 1.0,
                        z: 0.0,
                    },
                    180.0,
                ),
                8,
            ),
            (
                Mat4::from_scale(&Vec3 {
                    x: 4.0,
                    y: 1.0,
                    z: 1.0,
                }),
                15,
            ),
            (
                Mat4::from_scale(&Vec3 {
                    x: -4.0,
                    y: 1.0,
                    z: 1.0,
                }),
                8,
            ),
            (
                Mat4::from_scale(&Vec3 {
                    x: 1.0,
                    y: 1.0,
                    z: 0.0,
                }),
                15,
            ),
        ];

        for (transform, expected) in cases {
            let world = rc_ref!(&translation).mul_mat_value(&rc_ref!(&transform));
            let auto = render(&world, None);
            let stored = render(&world, Some(&model_normals));
            assert_eq!(auto[32 * 64 + 32], expected);
            assert_eq!(stored[32 * 64 + 32], expected, "transform={:?}", world.data);
            assert_eq!(stored, auto);
        }

        let opposite: Vec<f32> = model_normals.iter().map(|n| -n).collect();
        assert_eq!(
            render(&rc_ref!(&translation), Some(&opposite))[32 * 64 + 32],
            8
        );
    }

    #[test]
    fn test_decal_accepts_large_invertible_extents_and_rejects_collapsed_axes() {
        for extent in [4.0, 1e10, 1e20] {
            for collapsed in [false, true] {
                let target = Image::new(64, 64);
                let camera = Camera::new();
                let mut ctx = draw_context_64(&target, &camera, false);
                let receiver = *rc_ref!(&Mat4::from_translation(&Vec3 {
                    x: 0.0,
                    y: 0.0,
                    z: -5.0,
                }));
                rect(&mut ctx, &receiver, 2.0, 2.0, 3, DrawState::unshaded());
                let depth = ctx.depth.clone();
                ctx.decal_distance = Some(10.0);
                rect(
                    &mut ctx,
                    &Mat4::identity_value(),
                    if collapsed { 0.0 } else { extent },
                    extent,
                    8,
                    DrawState::unshaded(),
                );
                assert_eq!(
                    rc_ref!(&target).canvas.read_data(32, 32),
                    if collapsed { 3 } else { 8 }
                );
                assert_eq!(ctx.depth, depth);
            }
        }
    }

    #[test]
    fn test_decal_homogeneous_scene_scales_preserve_coverage_and_depth() {
        for scale in [1e-42, 1e-40, 1e-38, 1e-30, 1.0, 1e12, 1e20, 1e37] {
            for ortho in [false, true] {
                for angle in [0.0, 35.0] {
                    for kind in 0..3 {
                        let target = Image::new(64, 64);
                        let camera = Camera::new();
                        let rotation = Mat4::from_euler(&Vec3 {
                            x: 0.0,
                            y: angle,
                            z: 0.0,
                        });
                        let base = rc_ref!(&Mat4::from_translation(&Vec3 {
                            x: 2.0 * scale,
                            y: 0.0,
                            z: 0.0,
                        }))
                        .mul_mat_value(&rc_ref!(&rotation));
                        rc_mut!(&camera).near = scale;
                        rc_mut!(&camera).far = 10.0 * scale;
                        rc_mut!(&camera).ortho_size = ortho.then_some(8.0 * scale);
                        rc_mut!(&camera).transform = Mat4::from_rows(base.data);
                        let mut ctx = draw_context_64(&target, &camera, false);
                        let receiver =
                            base.mul_mat_value(&rc_ref!(&Mat4::from_translation(&Vec3 {
                                x: 0.0,
                                y: 0.0,
                                z: -5.0 * scale,
                            })));
                        rect(
                            &mut ctx,
                            &receiver,
                            2.0 * scale,
                            2.0 * scale,
                            3,
                            DrawState::unshaded(),
                        );
                        let baseline = rc_ref!(&target).canvas.data.clone();
                        assert!(
                            baseline.contains(&3),
                            "empty receiver scale={scale} ortho={ortho} angle={angle} kind={kind}"
                        );
                        let expected: Vec<_> = baseline
                            .iter()
                            .map(|&pixel| if pixel == 3 { 8 } else { pixel })
                            .collect();
                        let depth = ctx.depth.clone();
                        ctx.decal_distance = Some(10.0 * scale);
                        match kind {
                            0 => rect(
                                &mut ctx,
                                &base,
                                4.0 * scale,
                                4.0 * scale,
                                8,
                                DrawState::unshaded(),
                            ),
                            1 => elli(
                                &mut ctx,
                                &base,
                                4.0 * scale,
                                4.0 * scale,
                                8,
                                DrawState::unshaded(),
                            ),
                            _ => {
                                let texture = Image::new(1, 1);
                                rc_mut!(&texture).clear(8);
                                plane(
                                    &mut ctx,
                                    &base,
                                    &texture,
                                    ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)),
                                    4.0 * scale,
                                    4.0 * scale,
                                    None,
                                    DrawState::unshaded(),
                                );
                            }
                        }
                        assert!(
                            rc_ref!(&target).canvas.data == expected,
                            "scale={scale} ortho={ortho} angle={angle} kind={kind}"
                        );
                        assert_eq!(ctx.depth, depth);
                    }
                }
            }
        }
    }

    #[test]
    fn test_decal_projection_common_scale_preserves_exact_pixels() {
        let render = |scale| {
            let target = Image::new(64, 64);
            let camera = Camera::new();
            let mut ctx = draw_context_64(&target, &camera, false);
            let receiver = *rc_ref!(&Mat4::from_translation(&Vec3 {
                x: 0.0,
                y: 0.0,
                z: -5.0,
            }));
            rect(&mut ctx, &receiver, 2.0, 2.0, 3, DrawState::unshaded());
            let depth = ctx.depth.clone();
            ctx.vp = ctx.vp.map(|row| row.map(|value| value * scale));
            ctx.decal_distance = Some(10.0);
            rect(
                &mut ctx,
                &Mat4::identity_value(),
                4.0,
                4.0,
                8,
                DrawState::unshaded(),
            );
            assert_eq!(ctx.depth, depth);
            let pixels = rc_ref!(&target).canvas.data.clone();
            assert_eq!(pixels[32 * 64 + 32], 8);
            pixels
        };
        let ordinary = render(1.0);
        for scale in [1e-38, 1e-30, 1e30, 1e38] {
            assert_eq!(render(scale), ordinary, "projection scale={scale}");
        }
    }

    #[test]
    fn test_decal_projection_product_overflow_preserves_coverage() {
        for fov in [1.0, 30.0, 60.0] {
            let target = Image::new(64, 64);
            let camera = Camera::new();
            rc_mut!(&camera).fov = fov;
            let mut ctx = draw_context_64(&target, &camera, false);
            let receiver = *rc_ref!(&Mat4::from_translation(&Vec3 {
                x: 0.0,
                y: 0.0,
                z: -5.0,
            }));
            rect(&mut ctx, &receiver, 2.0, 2.0, 3, DrawState::unshaded());
            let expected: Vec<_> = rc_ref!(&target)
                .canvas
                .data
                .iter()
                .map(|&pixel| if pixel == 3 { 8 } else { pixel })
                .collect();
            ctx.decal_distance = Some(10.0);
            rect(
                &mut ctx,
                &Mat4::identity_value(),
                3e38,
                3e38,
                8,
                DrawState::unshaded(),
            );
            assert!(rc_ref!(&target).canvas.data == expected, "fov={fov}");
        }
    }

    #[test]
    fn test_decal_homogeneous_overflow_keeps_extrusion_boundary() {
        for projection_scale in [1.0, 1e-38] {
            let target = Image::new(64, 64);
            let camera = Camera::new();
            let mut ctx = draw_context_64(&target, &camera, false);
            let receiver = *rc_ref!(&Mat4::from_translation(&Vec3 {
                x: 0.0,
                y: 0.0,
                z: -0.11,
            }));
            rect(&mut ctx, &receiver, 0.02, 0.02, 3, DrawState::unshaded());
            let baseline = rc_ref!(&target).canvas.data.clone();
            assert!(baseline.contains(&3));
            ctx.vp = ctx.vp.map(|row| row.map(|value| value * projection_scale));
            ctx.decal_distance = Some(0.05);
            rect(
                &mut ctx,
                &Mat4::identity_value(),
                4.0,
                4.0,
                8,
                DrawState::unshaded(),
            );
            assert!(
                rc_ref!(&target).canvas.data == baseline,
                "projection scale={projection_scale}"
            );
        }
    }
}
