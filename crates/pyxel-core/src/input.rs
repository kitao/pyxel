use std::collections::HashMap;

use crate::key::{
    Key, KeyValue, GAMEPAD_AXIS_COUNT, GAMEPAD_KEY_START_INDEX, GAMEPAD_KEY_STRIDE,
    MOUSE_KEY_START_INDEX, MOUSE_POS_X, MOUSE_POS_Y, MOUSE_WHEEL_X, MOUSE_WHEEL_Y,
};
use crate::platform;
use crate::pyxel::{self, Pyxel};
use crate::utils::f32_to_i32;

#[derive(Clone, Copy, PartialEq)]
enum KeyState {
    Pressed,
    Released,
    PressedAndReleased,
    ReleasedAndPressed,
}

pub struct Input {
    mouse_visible: bool,
    key_states: HashMap<Key, (u64, KeyState)>,
    key_values: HashMap<Key, KeyValue>,
}

impl Input {
    pub fn new() -> Self {
        Self {
            mouse_visible: false,
            key_states: HashMap::new(),
            key_values: HashMap::new(),
        }
    }
}

impl Pyxel {
    // Query API

    pub fn is_button_down(&self, key: Key) -> bool {
        assert!(!Self::is_analog_key(key), "key must be a non-analog key");
        if let Some((frame_count, key_state)) = self.input.key_states.get(&key) {
            match key_state {
                KeyState::Pressed | KeyState::ReleasedAndPressed => true,
                KeyState::PressedAndReleased => Self::is_current_frame(*frame_count),
                KeyState::Released => false,
            }
        } else {
            false
        }
    }

    pub fn is_button_pressed(
        &self,
        key: Key,
        hold_frames: Option<u32>,
        repeat_frames: Option<u32>,
    ) -> bool {
        assert!(!Self::is_analog_key(key), "key must be a non-analog key");
        let Some((frame_count, key_state)) = self.input.key_states.get(&key) else {
            return false;
        };
        if *key_state == KeyState::Released {
            return false;
        }
        let elapsed = pyxel::elapsed_frames().wrapping_sub(*frame_count);
        if elapsed == 0 {
            return true;
        }
        if *key_state == KeyState::PressedAndReleased {
            return false;
        }

        // Key repeat logic
        let repeat = u64::from(repeat_frames.unwrap_or(0));
        if repeat == 0 {
            return false;
        }
        let hold = u64::from(hold_frames.unwrap_or(0));
        elapsed >= hold && (elapsed - hold).is_multiple_of(repeat)
    }

    pub fn is_button_released(&self, key: Key) -> bool {
        assert!(!Self::is_analog_key(key), "key must be a non-analog key");
        if let Some((frame_count, key_state)) = self.input.key_states.get(&key) {
            match key_state {
                KeyState::Pressed => false,
                _ => Self::is_current_frame(*frame_count),
            }
        } else {
            false
        }
    }

    pub fn button_value(&self, key: Key) -> KeyValue {
        assert!(Self::is_analog_key(key), "key must be an analog key");
        self.input.key_values.get(&key).copied().unwrap_or(0)
    }

    // Setter API

    pub fn set_mouse_visible(&mut self, visible: bool) {
        self.input.mouse_visible = visible;
    }

    pub fn set_mouse_position(&mut self, x: f32, y: f32) {
        let x = f32_to_i32(x);
        let y = f32_to_i32(y);
        self.set_button_value(MOUSE_POS_X, x);
        self.set_button_value(MOUSE_POS_Y, y);

        if !*pyxel::is_headless() {
            platform::set_mouse_pos(
                screen_to_window(x, self.system.screen_scale, self.system.screen_x),
                screen_to_window(y, self.system.screen_scale, self.system.screen_y),
            );
        }
    }

    pub fn set_button_state(&mut self, key: Key, state: bool) {
        if state {
            self.press_key(key);
        } else {
            self.release_key(key);
        }
    }

    pub fn set_button_value(&mut self, key: Key, value: KeyValue) {
        match key {
            MOUSE_POS_X => *pyxel::mouse_x() = value,
            MOUSE_POS_Y => *pyxel::mouse_y() = value,
            MOUSE_WHEEL_Y => *pyxel::mouse_wheel() = value,
            _ => {}
        }
        self.input.key_values.insert(key, value);
    }

    #[doc(hidden)]
    pub fn take_builder_events(&self) -> Vec<crate::BuilderEvent> {
        let mut events = crate::platform::builder_input::take();
        for event in &mut events {
            event.x = ((event.x - self.system.screen_x as f32) / self.system.screen_scale).floor();
            event.y = ((event.y - self.system.screen_y as f32) / self.system.screen_scale).floor();
        }
        events
    }

    pub fn set_input_text(&mut self, text: &str) {
        pyxel::input_text().clear();
        self.add_input_text(text);
    }

    pub fn set_dropped_files<S: AsRef<str>>(&mut self, files: &[S]) {
        pyxel::dropped_files().clear();
        for file in files {
            self.add_dropped_file(file.as_ref());
        }
    }

    // Internal API

    pub(crate) fn start_input_frame(&mut self) {
        self.input.key_values.insert(MOUSE_WHEEL_X, 0);
        self.input.key_values.insert(MOUSE_WHEEL_Y, 0);
        *pyxel::mouse_wheel() = 0;
        pyxel::input_keys().clear();
        pyxel::input_text().clear();
        pyxel::dropped_files().clear();
    }

    pub(crate) fn reset_key(&mut self, key: Key) {
        crate::platform::builder_input::consume_key(key);
        self.input.key_states.remove(&key);
    }

    pub(crate) fn press_key(&mut self, key: Key) {
        // Detect release-then-press within the same frame
        let key_state = if self.is_same_frame_transition(key, KeyState::Pressed) {
            KeyState::ReleasedAndPressed
        } else {
            KeyState::Pressed
        };
        self.input
            .key_states
            .insert(key, (*pyxel::elapsed_frames(), key_state));

        if key < MOUSE_KEY_START_INDEX {
            pyxel::input_keys().push(key);
        }
    }

    pub(crate) fn release_key(&mut self, key: Key) {
        // Detect press-then-release within the same frame
        let key_state = if self.is_same_frame_transition(key, KeyState::Released) {
            KeyState::PressedAndReleased
        } else {
            KeyState::Released
        };
        self.input
            .key_states
            .insert(key, (*pyxel::elapsed_frames(), key_state));
    }

    pub(crate) fn set_key_value(&mut self, key: Key, mut value: KeyValue) {
        match key {
            MOUSE_POS_X => {
                value = ((i64::from(value) - i64::from(self.system.screen_x)) as f32
                    / self.system.screen_scale) as i32;
            }
            MOUSE_POS_Y => {
                value = ((i64::from(value) - i64::from(self.system.screen_y)) as f32
                    / self.system.screen_scale) as i32;
            }
            MOUSE_WHEEL_X | MOUSE_WHEEL_Y => {
                value = value.saturating_add(self.button_value(key));
            }
            _ => {}
        }
        self.set_button_value(key, value);
    }

    pub(crate) fn add_input_text(&mut self, text: &str) {
        *pyxel::input_text() += text;
    }

    pub(crate) fn add_dropped_file(&mut self, filename: &str) {
        pyxel::dropped_files().push(filename.to_string());
    }

    pub(crate) fn is_mouse_visible(&self) -> bool {
        self.input.mouse_visible
    }

    // Helpers

    fn is_current_frame(frame_count: u64) -> bool {
        frame_count == *pyxel::elapsed_frames()
    }

    fn is_same_frame_transition(&self, key: Key, current_state: KeyState) -> bool {
        matches!(
            self.input.key_states.get(&key),
            Some((frame, state)) if Self::is_current_frame(*frame) && *state != current_state
        )
    }

    fn is_analog_key(key: Key) -> bool {
        matches!(
            key,
            MOUSE_POS_X | MOUSE_POS_Y | MOUSE_WHEEL_X | MOUSE_WHEEL_Y
        ) || (key >= GAMEPAD_KEY_START_INDEX && (key % GAMEPAD_KEY_STRIDE) < GAMEPAD_AXIS_COUNT)
    }
}

fn screen_to_window(position: i32, scale: f32, offset: i32) -> i32 {
    // Keep the product precise so rounding cannot land below the requested pixel.
    let position = position as f64 * scale as f64;
    // Round away from zero to match truncation when reading window coordinates.
    (position.abs().ceil().copysign(position) + f64::from(offset)) as i32
}

#[cfg(test)]
mod tests {
    use super::*;

    fn test_pyxel() -> Pyxel {
        Pyxel {
            system: crate::system::System::new(30, crate::key::KEY_ESCAPE, true),
            resource: crate::resource::Resource::new(None, Some(0), 30),
            input: Input::new(),
            graphics: None,
        }
    }

    #[test]
    fn mouse_position_round_trips_through_window_coordinates() {
        let mut pyxel = test_pyxel();
        pyxel.system.screen_x = 10;
        pyxel.system.screen_y = 20;
        let saved_mouse = (*pyxel::mouse_x(), *pyxel::mouse_y());

        let cases = [
            (1.0, (3, 5), (13, 25)),
            (2.0, (3, 5), (16, 30)),
            (1.25, (3, 5), (14, 27)),
            (1.5, (3, 5), (15, 28)),
            (1.075, (120, 40), (140, 64)),
            (1.25, (-3, -5), (6, 13)),
            (2.75, (42, 17), (126, 67)),
        ];

        let actual = cases.map(|(scale, (x, y), _)| {
            pyxel.system.screen_scale = scale;
            let window = (
                screen_to_window(x, scale, 10),
                screen_to_window(y, scale, 20),
            );
            pyxel.set_key_value(MOUSE_POS_X, window.0);
            pyxel.set_key_value(MOUSE_POS_Y, window.1);
            (window, (*pyxel::mouse_x(), *pyxel::mouse_y()))
        });
        *pyxel::mouse_x() = saved_mouse.0;
        *pyxel::mouse_y() = saved_mouse.1;
        assert_eq!(actual, cases.map(|(_, logical, window)| (window, logical)));
    }

    #[test]
    fn mouse_window_coordinates_saturate_after_translation() {
        for (position, scale, offset, expected) in [
            (i32::MAX, 1.0, 10, i32::MAX),
            (i32::MIN, 1.0, -10, i32::MIN),
            (i32::MAX, 2.0, -10, i32::MAX),
            (i32::MIN, 2.0, 10, i32::MIN),
            (i32::MAX, 1.0, -10, i32::MAX - 10),
            (i32::MIN, 1.0, 10, i32::MIN + 10),
        ] {
            assert_eq!(screen_to_window(position, scale, offset), expected);
        }
    }

    #[test]
    fn mouse_screen_coordinates_preserve_wide_differences() {
        let mut pyxel = test_pyxel();
        pyxel.system.screen_scale = 2.0;
        pyxel.system.screen_x = 1024;
        pyxel.system.screen_y = -1025;
        let saved_mouse = (*pyxel::mouse_x(), *pyxel::mouse_y());

        // Each difference exceeds i32, but the scaled coordinates fit exactly.
        pyxel.set_key_value(MOUSE_POS_X, i32::MIN);
        pyxel.set_key_value(MOUSE_POS_Y, i32::MAX);
        let actual = (
            (*pyxel::mouse_x(), *pyxel::mouse_y()),
            (
                pyxel.button_value(MOUSE_POS_X),
                pyxel.button_value(MOUSE_POS_Y),
            ),
        );
        *pyxel::mouse_x() = saved_mouse.0;
        *pyxel::mouse_y() = saved_mouse.1;
        assert_eq!(
            actual,
            (
                (-1_073_742_336, 1_073_742_336),
                (-1_073_742_336, 1_073_742_336)
            )
        );
    }

    #[test]
    fn button_repeat_continues_across_frame_count_wrap() {
        let mut pyxel = test_pyxel();
        let start = u64::from(u32::MAX) - 1;
        pyxel
            .input
            .key_states
            .insert(crate::key::KEY_A, (start, KeyState::Pressed));
        let saved_frames = *pyxel::elapsed_frames();

        let actual = [0, 1, 2, 3, 4, 5].map(|offset| {
            *pyxel::elapsed_frames() = start + offset;
            pyxel.is_button_pressed(crate::key::KEY_A, Some(3), Some(2))
        });
        *pyxel::elapsed_frames() = saved_frames;
        assert_eq!(actual, [true, false, false, true, false, true]);
    }

    #[test]
    fn old_button_events_do_not_recur_after_a_full_frame_count_cycle() {
        use crate::key::{KEY_A, KEY_B};

        let mut pyxel = test_pyxel();
        pyxel
            .input
            .key_states
            .insert(KEY_A, (0, KeyState::PressedAndReleased));
        pyxel.input.key_states.insert(KEY_B, (0, KeyState::Pressed));

        let saved_frames = *pyxel::elapsed_frames();
        *pyxel::elapsed_frames() = 1 << 32;
        assert!(!pyxel.is_button_down(KEY_A));
        assert!(!pyxel.is_button_pressed(KEY_A, None, None));
        assert!(!pyxel.is_button_released(KEY_A));
        assert!(!pyxel.is_button_pressed(KEY_B, None, None));

        // 2^32 is one frame past a multiple of three.
        assert!(!pyxel.is_button_pressed(KEY_B, None, Some(3)));
        assert!(pyxel.is_button_pressed(KEY_B, Some(1), Some(3)));
        *pyxel::elapsed_frames() = saved_frames;
    }

    #[test]
    fn wheel_events_accumulate_per_frame_while_overrides_replace() {
        let mut pyxel = test_pyxel();
        let saved_wheel = *pyxel::mouse_wheel();
        for (events, expected) in [
            ([(2, 1), (3, 1), (0, 1)], (5, 3)),
            ([(4, 3), (-1, -1), (0, 0)], (3, 2)),
        ] {
            pyxel.start_input_frame();
            for (x, y) in events {
                pyxel.set_key_value(MOUSE_WHEEL_X, x);
                pyxel.set_key_value(MOUSE_WHEEL_Y, y);
            }
            assert_eq!(
                (
                    pyxel.button_value(MOUSE_WHEEL_X),
                    pyxel.button_value(MOUSE_WHEEL_Y)
                ),
                expected,
            );
            assert_eq!(*pyxel::mouse_wheel(), expected.1);
        }

        pyxel.start_input_frame();
        assert_eq!(pyxel.button_value(MOUSE_WHEEL_X), 0);
        assert_eq!(pyxel.button_value(MOUSE_WHEEL_Y), 0);
        assert_eq!(*pyxel::mouse_wheel(), 0);
        pyxel.set_button_value(MOUSE_WHEEL_Y, 7);
        pyxel.set_button_value(MOUSE_WHEEL_Y, 9);
        assert_eq!(pyxel.button_value(MOUSE_WHEEL_Y), 9);
        assert_eq!(*pyxel::mouse_wheel(), 9);
        *pyxel::mouse_wheel() = saved_wheel;
    }
}
