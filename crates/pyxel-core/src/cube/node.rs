use std::cell::RefCell;
use std::collections::HashSet;
use std::rc::{Rc, Weak};

use crate::cube::camera::RcCamera;
use crate::cube::collider::RcCollider;
use crate::cube::mat4::{Mat4, RcMat4};
use crate::cube::shading::RcShading;
use crate::cube::vec3::{RcVec3, Vec3};

pub type WeakNode = Weak<RefCell<Node>>;

// Weak parent links prevent reference cycles with the owned children.
pub struct Node {
    pub name: String,
    pub transform: RcMat4,
    pub active: bool,
    pub visible: bool,
    pub opacity: f32,
    pub outline: Option<u8>,
    pub camera: Option<RcCamera>,
    pub shading: Option<RcShading>,
    pub collider: Option<RcCollider>,
    pub tags: HashSet<String>,
    pub parent: Option<WeakNode>,
    pub children: Vec<RcNode>,
    // Logical destruction remains visible after deferred detachment.
    pub destroyed: bool,
    pub(crate) destroy_notified: bool,
    pub(crate) destroy_processed: bool,
    pub(crate) contact_cache: Option<Box<crate::cube::scene::ContactCache>>,
}

define_rc_type!(RcNode, Node);

pub type OutlineSnapshot = Rc<std::collections::HashMap<usize, ((usize, u8), WeakNode)>>;

#[derive(Default)]
struct OutlineRegistry {
    roots: std::collections::HashMap<usize, WeakNode>,
    snapshot: Option<OutlineSnapshot>,
}
thread_local! {
    static OUTLINES: RefCell<OutlineRegistry> = RefCell::new(OutlineRegistry::default());
}

impl Drop for Node {
    fn drop(&mut self) {
        if self.outline.is_some() || !self.children.is_empty() {
            let _ = OUTLINES.try_with(|cell| {
                let mut registry = cell.borrow_mut();
                registry.roots.remove(&(std::ptr::from_ref(self) as usize));
                registry.snapshot = None;
            });
        }
    }
}

impl Node {
    pub fn set_outline(node: &RcNode, color: Option<u8>) {
        let mut receiver = rc_mut!(node);
        if receiver.outline == color {
            return;
        }
        receiver.outline = color;
        let key = std::ptr::from_ref(&*receiver) as usize;
        OUTLINES.with(|cell| {
            let mut registry = cell.borrow_mut();
            registry.snapshot = None;
            if color.is_some() {
                registry.roots.insert(key, Rc::downgrade(node));
            } else {
                registry.roots.remove(&key);
            }
        });
    }

    fn invalidate_outline_snapshot() {
        OUTLINES.with(|cell| cell.borrow_mut().snapshot = None);
    }

    pub fn frozen_outlines() -> OutlineSnapshot {
        OUTLINES.with(|cell| {
            let mut registry = cell.borrow_mut();
            if let Some(snapshot) = &registry.snapshot {
                return Rc::clone(snapshot);
            }
            let mut styles = std::collections::HashMap::new();
            let mut stack = Vec::new();
            for root in registry.roots.values().filter_map(Weak::upgrade) {
                let color = rc_ref!(&root).outline.unwrap();
                let owner = Rc::as_ptr(&root) as usize;
                stack.push(root);
                while let Some(node) = stack.pop() {
                    let id = Rc::as_ptr(&node) as usize;
                    let state = rc_ref!(&node);
                    if id != owner && state.outline.is_some() {
                        continue;
                    }
                    stack.extend(state.children.iter().cloned());
                    // Keep the allocation identity stable without keeping unrelated actors alive.
                    styles.insert(id, ((owner, color), Rc::downgrade(&node)));
                }
            }
            let snapshot = Rc::new(styles);
            registry.snapshot = Some(Rc::clone(&snapshot));
            snapshot
        })
    }

    pub fn new() -> RcNode {
        new_rc_type!(Node {
            name: String::new(),
            transform: Mat4::identity(),
            active: true,
            visible: true,
            opacity: 1.0,
            outline: None,
            camera: None,
            shading: None,
            collider: None,
            tags: HashSet::new(),
            parent: None,
            children: Vec::new(),
            destroyed: false,
            destroy_notified: false,
            destroy_processed: false,
            contact_cache: None,
        })
    }

    // Hierarchy operations

    pub fn add_child(parent: &RcNode, child: &RcNode) -> bool {
        if rc_ref!(parent).destroyed || rc_ref!(child).destroyed {
            return false;
        }
        if Rc::ptr_eq(parent, child) || Self::is_ancestor_of(child, parent) {
            return false;
        }
        Self::invalidate_outline_snapshot();
        Self::detach(child);
        rc_mut!(child).parent = Some(Rc::downgrade(parent));
        rc_mut!(parent).children.push(child.clone());
        true
    }

    pub fn remove_child(parent: &RcNode, child: &RcNode) -> bool {
        let is_direct_child = Self::parent(child).is_some_and(|p| Rc::ptr_eq(&p, parent));
        if !is_direct_child {
            return false;
        }
        Self::invalidate_outline_snapshot();
        rc_mut!(child).parent = None;
        rc_mut!(parent).children.retain(|c| !Rc::ptr_eq(c, child));
        true
    }

    pub fn detach(child: &RcNode) {
        let parent_rc = rc_ref!(child).parent.as_ref().and_then(Weak::upgrade);
        if let Some(parent_rc) = parent_rc {
            Self::invalidate_outline_snapshot();
            rc_mut!(&parent_rc)
                .children
                .retain(|c| !Rc::ptr_eq(c, child));
        }
        rc_mut!(child).parent = None;
    }

    // Keep tree links until Node.update notifies and detaches destroyed nodes leaf-first.
    pub fn destroy(node: &RcNode) {
        let mut node_ref = rc_mut!(node);
        node_ref.destroyed = true;
        for child in &node_ref.children {
            Self::destroy(child);
        }
    }

    fn is_ancestor_of(candidate: &RcNode, node: &RcNode) -> bool {
        let mut current = Self::parent(node);
        while let Some(parent) = current {
            if Rc::ptr_eq(&parent, candidate) {
                return true;
            }
            current = Self::parent(&parent);
        }
        false
    }

    pub fn parent(node: &RcNode) -> Option<RcNode> {
        rc_ref!(node).parent.as_ref().and_then(Weak::upgrade)
    }

    pub fn children(node: &RcNode) -> Vec<RcNode> {
        rc_ref!(node).children.clone()
    }

    // Subtree DFS pre-order; returns every node whose `name` matches.
    pub fn find_by_name(start: &RcNode, name: &str) -> Vec<RcNode> {
        let mut out = Vec::new();
        Self::collect_matching(start, &|node| node.name == name, &mut out);
        out
    }

    // Subtree DFS pre-order; returns every node carrying any of `tags`.
    pub fn find_by_tags(start: &RcNode, tags: &[String]) -> Vec<RcNode> {
        let mut out = Vec::new();
        Self::collect_matching(
            start,
            &|node| tags.iter().any(|tag| node.tags.contains(tag)),
            &mut out,
        );
        out
    }

    fn collect_matching(node: &RcNode, matches: &dyn Fn(&Node) -> bool, out: &mut Vec<RcNode>) {
        let node_ref = rc_ref!(node);
        if matches(&node_ref) {
            out.push(node.clone());
        }
        for child in &node_ref.children {
            Self::collect_matching(child, matches, out);
        }
    }

    // Local transform basis columns, normalized. Pyxel Cube convention:
    // forward = -Z axis, right = +X axis, up = +Y axis.
    pub fn forward(node: &RcNode) -> RcVec3 {
        let t_rc = rc_ref!(node).transform.clone();
        let t = rc_ref!(&t_rc);
        let len_sq = t.data[0][2].powi(2) + t.data[1][2].powi(2) + t.data[2][2].powi(2);
        if len_sq < 1e-24 {
            return Vec3::forward();
        }
        let axis = Vec3 {
            x: t.data[0][2],
            y: t.data[1][2],
            z: t.data[2][2],
        };
        if let Some(len) = axis.wide_length(len_sq) {
            return Vec3::new(
                (-f64::from(axis.x) / len) as f32,
                (-f64::from(axis.y) / len) as f32,
                (-f64::from(axis.z) / len) as f32,
            );
        }
        let inv = 1.0 / len_sq.sqrt();
        Vec3::new(
            -t.data[0][2] * inv,
            -t.data[1][2] * inv,
            -t.data[2][2] * inv,
        )
    }

    pub fn right(node: &RcNode) -> RcVec3 {
        let t_rc = rc_ref!(node).transform.clone();
        let t = rc_ref!(&t_rc);
        let len_sq = t.data[0][0].powi(2) + t.data[1][0].powi(2) + t.data[2][0].powi(2);
        if len_sq < 1e-24 {
            return Vec3::right();
        }
        let axis = Vec3 {
            x: t.data[0][0],
            y: t.data[1][0],
            z: t.data[2][0],
        };
        if let Some(len) = axis.wide_length(len_sq) {
            return Vec3::new(
                (f64::from(axis.x) / len) as f32,
                (f64::from(axis.y) / len) as f32,
                (f64::from(axis.z) / len) as f32,
            );
        }
        let inv = 1.0 / len_sq.sqrt();
        Vec3::new(t.data[0][0] * inv, t.data[1][0] * inv, t.data[2][0] * inv)
    }

    pub fn up(node: &RcNode) -> RcVec3 {
        let t_rc = rc_ref!(node).transform.clone();
        let t = rc_ref!(&t_rc);
        let len_sq = t.data[0][1].powi(2) + t.data[1][1].powi(2) + t.data[2][1].powi(2);
        if len_sq < 1e-24 {
            return Vec3::up();
        }
        let axis = Vec3 {
            x: t.data[0][1],
            y: t.data[1][1],
            z: t.data[2][1],
        };
        if let Some(len) = axis.wide_length(len_sq) {
            return Vec3::new(
                (f64::from(axis.x) / len) as f32,
                (f64::from(axis.y) / len) as f32,
                (f64::from(axis.z) / len) as f32,
            );
        }
        let inv = 1.0 / len_sq.sqrt();
        Vec3::new(t.data[0][1] * inv, t.data[1][1] * inv, t.data[2][1] * inv)
    }

    pub fn world_transform(node: &RcNode) -> RcMat4 {
        Mat4::from_rows(Self::world_transform_value(node).data)
    }

    // Compose ancestor transforms without allocating an Rc at each level.
    pub fn world_transform_value(node: &RcNode) -> Mat4 {
        let local_rc = &rc_ref!(node).transform;
        let local = rc_ref!(local_rc);
        match Self::parent(node) {
            Some(parent) => Self::world_transform_value(&parent).mul_mat_value(&local),
            None => *local,
        }
    }

    // Compose first so reflections canceled by descendants preserve angular directions.
    pub(crate) fn world_rotation_value(node: &RcNode) -> Mat4 {
        Self::world_transform_value(node).rot_value().matrix_value()
    }

    // Shading and camera inherit the closest non-None ancestor value.
    pub fn effective_shading(node: &RcNode) -> Option<RcShading> {
        if let Some(s) = rc_ref!(node).shading.clone() {
            return Some(s);
        }
        Self::parent(node).and_then(|p| Self::effective_shading(&p))
    }

    pub fn effective_camera(node: &RcNode) -> Option<RcCamera> {
        if let Some(c) = rc_ref!(node).camera.clone() {
            return Some(c);
        }
        Self::parent(node).and_then(|p| Self::effective_camera(&p))
    }

    pub fn effective_opacity(node: &RcNode) -> f32 {
        let mut opacity = rc_ref!(node).opacity;
        let mut parent = Self::parent(node);
        while let Some(node) = parent {
            opacity *= rc_ref!(&node).opacity;
            parent = Self::parent(&node);
        }
        opacity
    }

    pub fn effective_active(node: &RcNode, root: Option<&RcNode>) -> bool {
        Self::is_enabled(node, root, |node| node.active)
    }

    pub fn effective_visible(node: &RcNode, root: Option<&RcNode>) -> bool {
        Self::is_enabled(node, root, |node| node.visible)
    }

    // Callbacks can reparent a node. Ancestors above the traversal root still apply.
    fn is_enabled(node: &RcNode, root: Option<&RcNode>, enabled: impl Fn(&Self) -> bool) -> bool {
        let mut in_subtree = root.is_none();
        let mut current = Some(node.clone());
        while let Some(node) = current {
            let state = rc_ref!(&node);
            if !enabled(&state) {
                return false;
            }
            in_subtree |= root.is_some_and(|root| Rc::ptr_eq(&node, root));
            current = state.parent.as_ref().and_then(Weak::upgrade);
        }
        in_subtree
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cube::vec3::Vec3;

    #[test]
    fn test_add_child() {
        let p = Node::new();
        let c = Node::new();
        Node::add_child(&p, &c);
        assert_eq!(rc_ref!(&p).children.len(), 1);
        assert!(Rc::ptr_eq(&Node::parent(&c).unwrap(), &p));
    }

    #[test]
    fn test_add_child_rejects_self_parenting() {
        let n = Node::new();
        Node::add_child(&n, &n);
        assert!(rc_ref!(&n).children.is_empty());
        assert!(Node::parent(&n).is_none());
    }

    #[test]
    fn test_add_child_rejects_ancestor_cycle() {
        let root = Node::new();
        let mid = Node::new();
        let leaf = Node::new();
        Node::add_child(&root, &mid);
        Node::add_child(&mid, &leaf);

        Node::add_child(&leaf, &root);
        assert!(Node::parent(&root).is_none());
        assert!(Rc::ptr_eq(&Node::parent(&mid).unwrap(), &root));
        assert!(Rc::ptr_eq(&Node::parent(&leaf).unwrap(), &mid));
    }

    #[test]
    fn test_destroy_marks_subtree_without_detaching() {
        let root = Node::new();
        let mid = Node::new();
        let leaf = Node::new();
        Node::add_child(&root, &mid);
        Node::add_child(&mid, &leaf);

        Node::destroy(&mid);
        assert!(!rc_ref!(&root).destroyed);
        assert!(rc_ref!(&mid).destroyed);
        assert!(rc_ref!(&leaf).destroyed);
        assert_eq!(Node::children(&root).len(), 1);
        assert_eq!(Node::children(&mid).len(), 1);
    }

    #[test]
    fn test_reparent() {
        let p1 = Node::new();
        let p2 = Node::new();
        let c = Node::new();
        Node::add_child(&p1, &c);
        Node::add_child(&p2, &c);
        assert_eq!(rc_ref!(&p1).children.len(), 0);
        assert_eq!(rc_ref!(&p2).children.len(), 1);
        assert!(Rc::ptr_eq(&Node::parent(&c).unwrap(), &p2));
    }

    #[test]
    fn test_remove_child() {
        let p = Node::new();
        let c = Node::new();
        Node::add_child(&p, &c);
        Node::remove_child(&p, &c);
        assert!(rc_ref!(&p).children.is_empty());
        assert!(Node::parent(&c).is_none());
    }

    #[test]
    fn test_remove_child_rejects_non_child() {
        let p1 = Node::new();
        let p2 = Node::new();
        let c = Node::new();
        Node::add_child(&p2, &c);
        Node::remove_child(&p1, &c);
        assert!(rc_ref!(&p1).children.is_empty());
        assert_eq!(rc_ref!(&p2).children.len(), 1);
        assert!(Rc::ptr_eq(&Node::parent(&c).unwrap(), &p2));
    }

    #[test]
    fn test_destroy() {
        let p = Node::new();
        let c = Node::new();
        Node::add_child(&p, &c);
        Node::destroy(&c);
        assert!(rc_ref!(&c).destroyed);
        assert_eq!(rc_ref!(&p).children.len(), 1);
        assert!(Node::parent(&c).is_some());
    }

    #[test]
    fn test_find_by_name() {
        let root = Node::new();
        let a = Node::new();
        let b = Node::new();
        rc_mut!(&a).name = "head".to_string();
        rc_mut!(&b).name = "arm".to_string();
        Node::add_child(&root, &a);
        Node::add_child(&root, &b);

        let found = Node::find_by_name(&root, "arm");
        assert_eq!(found.len(), 1);
        assert!(Rc::ptr_eq(&found[0], &b));
    }

    #[test]
    fn test_find_by_name_self() {
        let n = Node::new();
        rc_mut!(&n).name = "self".to_string();
        let found = Node::find_by_name(&n, "self");
        assert_eq!(found.len(), 1);
        assert!(Rc::ptr_eq(&found[0], &n));
    }

    #[test]
    fn test_find_by_name_missing() {
        let n = Node::new();
        assert!(Node::find_by_name(&n, "absent").is_empty());
    }

    #[test]
    fn test_find_by_name_multiple_matches() {
        let root = Node::new();
        let a = Node::new();
        let b = Node::new();
        rc_mut!(&a).name = "zako".to_string();
        rc_mut!(&b).name = "zako".to_string();
        Node::add_child(&root, &a);
        Node::add_child(&root, &b);

        let found = Node::find_by_name(&root, "zako");
        assert_eq!(found.len(), 2);
        assert!(found.iter().any(|node| Rc::ptr_eq(node, &a)));
        assert!(found.iter().any(|node| Rc::ptr_eq(node, &b)));
    }

    #[test]
    fn test_find_by_tags_single() {
        let root = Node::new();
        let a = Node::new();
        let b = Node::new();
        rc_mut!(&a).tags = HashSet::from(["enemy".to_string()]);
        rc_mut!(&b).tags = HashSet::from(["player".to_string()]);
        Node::add_child(&root, &a);
        Node::add_child(&root, &b);

        let found = Node::find_by_tags(&root, &["enemy".to_string()]);
        assert_eq!(found.len(), 1);
        assert!(Rc::ptr_eq(&found[0], &a));
    }

    #[test]
    fn test_find_by_tags_any_match() {
        let root = Node::new();
        let a = Node::new();
        rc_mut!(&a).tags = HashSet::from(["enemy".to_string(), "boss".to_string()]);
        Node::add_child(&root, &a);

        let found = Node::find_by_tags(&root, &["boss".to_string(), "player".to_string()]);
        assert_eq!(found.len(), 1);
        assert!(Rc::ptr_eq(&found[0], &a));
    }

    #[test]
    fn test_forward_identity() {
        let n = Node::new();
        let f = Node::forward(&n);
        let f = rc_ref!(&f);
        assert_eq!((f.x, f.y, f.z), (0.0, 0.0, -1.0));
    }

    #[test]
    fn test_right_identity() {
        let n = Node::new();
        let r = Node::right(&n);
        let r = rc_ref!(&r);
        assert_eq!((r.x, r.y, r.z), (1.0, 0.0, 0.0));
    }

    #[test]
    fn test_up_identity() {
        let n = Node::new();
        let u = Node::up(&n);
        let u = rc_ref!(&u);
        assert_eq!((u.x, u.y, u.z), (0.0, 1.0, 0.0));
    }

    #[test]
    fn test_world_transform_root() {
        let n = Node::new();
        rc_mut!(&n).transform = Mat4::from_translation(&rc_ref!(&Vec3::new(1.0, 2.0, 3.0)));
        let world = Node::world_transform(&n);
        let world = rc_ref!(&world);
        let pos = world.pos();
        let pos = rc_ref!(&pos);
        assert_eq!(pos.x, 1.0);
        assert_eq!(pos.y, 2.0);
        assert_eq!(pos.z, 3.0);
    }

    #[test]
    fn test_world_transform_nested() {
        let p = Node::new();
        let c = Node::new();
        rc_mut!(&p).transform = Mat4::from_translation(&rc_ref!(&Vec3::new(1.0, 0.0, 0.0)));
        rc_mut!(&c).transform = Mat4::from_translation(&rc_ref!(&Vec3::new(0.0, 2.0, 0.0)));
        Node::add_child(&p, &c);

        let world = Node::world_transform(&c);
        let world = rc_ref!(&world);
        let pos = world.pos();
        let pos = rc_ref!(&pos);
        assert_eq!(pos.x, 1.0);
        assert_eq!(pos.y, 2.0);
    }

    #[test]
    fn test_effective_active_cascade() {
        let p = Node::new();
        let c = Node::new();
        Node::add_child(&p, &c);
        assert!(Node::effective_active(&c, None));

        rc_mut!(&p).active = false;
        assert!(!Node::effective_active(&c, None));
    }

    #[test]
    fn test_effective_visible_cascade() {
        let p = Node::new();
        let c = Node::new();
        Node::add_child(&p, &c);
        assert!(Node::effective_visible(&c, None));

        rc_mut!(&p).visible = false;
        assert!(!Node::effective_visible(&c, None));
    }

    #[test]
    fn test_forward_after_y_rotation() {
        // Rotate the node 90° around Y. The forward axis (-Z in
        // node-local) becomes -X in world space.
        let n = Node::new();
        let rot = Mat4::from_axis_angle(
            &Vec3 {
                x: 0.0,
                y: 1.0,
                z: 0.0,
            },
            90.0,
        );
        rc_mut!(&n).transform = rot;

        let f = Node::forward(&n);
        let f = rc_ref!(&f);
        assert!((f.x - (-1.0)).abs() < 1e-4);
        assert!(f.y.abs() < 1e-4);
        assert!(f.z.abs() < 1e-4);
    }

    #[test]
    fn test_forward_normalized_under_non_uniform_scale() {
        let n = Node::new();
        let scale = Mat4::from_scale(&Vec3 {
            x: 2.0,
            y: 3.0,
            z: 4.0,
        });
        rc_mut!(&n).transform = scale;

        let f = Node::forward(&n);
        let f = rc_ref!(&f);
        let len = (f.x * f.x + f.y * f.y + f.z * f.z).sqrt();
        assert_eq!(len, 1.0);
    }

    #[test]
    fn test_forward_falls_back_when_column_zero() {
        let n = Node::new();
        let zero_z = Mat4::from_rows([
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]);
        rc_mut!(&n).transform = zero_z;

        let f = Node::forward(&n);
        let f = rc_ref!(&f);
        assert_eq!((f.x, f.y, f.z), (0.0, 0.0, -1.0));
    }

    #[test]
    fn test_effective_shading_cascade_resolves_ancestor() {
        use crate::cube::shading::Shading;

        let root = Node::new();
        let mid = Node::new();
        let leaf = Node::new();
        let palette = [0x000000u32 as crate::image::Rgb24; 4];
        let shading = Shading::new(&palette);
        rc_mut!(&root).shading = Some(shading.clone());
        Node::add_child(&root, &mid);
        Node::add_child(&mid, &leaf);

        let resolved = Node::effective_shading(&leaf).unwrap();
        assert!(Rc::ptr_eq(&resolved, &shading));
    }

    #[test]
    fn test_effective_shading_uses_self_when_set() {
        use crate::cube::shading::Shading;

        let root = Node::new();
        let leaf = Node::new();
        let palette = [0x000000u32 as crate::image::Rgb24; 4];
        let root_shading = Shading::new(&palette);
        let leaf_shading = Shading::new(&palette);
        rc_mut!(&root).shading = Some(root_shading);
        rc_mut!(&leaf).shading = Some(leaf_shading.clone());
        Node::add_child(&root, &leaf);

        let resolved = Node::effective_shading(&leaf).unwrap();
        assert!(Rc::ptr_eq(&resolved, &leaf_shading));
    }

    #[test]
    fn test_effective_camera_cascade_resolves_ancestor() {
        use crate::cube::camera::Camera;

        let root = Node::new();
        let leaf = Node::new();
        Node::add_child(&root, &leaf);
        let camera = Camera::new();
        rc_mut!(&root).camera = Some(camera.clone());

        let resolved = Node::effective_camera(&leaf).unwrap();
        assert!(Rc::ptr_eq(&resolved, &camera));
    }

    #[test]
    fn test_effective_camera_uses_self_when_set() {
        use crate::cube::camera::Camera;

        let root = Node::new();
        let leaf = Node::new();
        Node::add_child(&root, &leaf);
        let root_camera = Camera::new();
        let leaf_camera = Camera::new();
        rc_mut!(&root).camera = Some(root_camera);
        rc_mut!(&leaf).camera = Some(leaf_camera.clone());

        let resolved = Node::effective_camera(&leaf).unwrap();
        assert!(Rc::ptr_eq(&resolved, &leaf_camera));
    }

    #[test]
    fn test_effective_camera_none_when_unset() {
        let root = Node::new();
        assert!(Node::effective_camera(&root).is_none());
    }

    #[test]
    fn test_world_transform_deep_chain() {
        let root = Node::new();
        let a = Node::new();
        let b = Node::new();
        rc_mut!(&a).transform = Mat4::from_translation(&Vec3 {
            x: 1.0,
            y: 0.0,
            z: 0.0,
        });
        rc_mut!(&b).transform = Mat4::from_translation(&Vec3 {
            x: 2.0,
            y: 0.0,
            z: 0.0,
        });
        Node::add_child(&root, &a);
        Node::add_child(&a, &b);

        let world = Node::world_transform(&b);
        let pos = rc_ref!(&world).pos();
        let pos = rc_ref!(&pos);
        assert_eq!(pos.x, 3.0);
    }
}
