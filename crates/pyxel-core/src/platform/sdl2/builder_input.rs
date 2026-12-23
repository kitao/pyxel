use std::cell::RefCell;
use std::ffi::CStr;

use super::platform_sdl2::PlatformSdl2;
use super::poll_events::mouse_button_to_key;
#[allow(clippy::wildcard_imports)]
use super::sdl2_sys::*;
use crate::key::{Key, MOUSE_BUTTON_LEFT};

#[derive(Default)]
pub struct BuilderEvent {
    pub kind: &'static str,
    pub timestamp: u32,
    pub pointer: (i64, i64),
    pub device: &'static str,
    pub x: f32,
    pub y: f32,
    pub button: Key,
    pub key: Key,
    pub text: String,
    pub dx: i32,
    pub dy: i32,
    pub modifiers: u16,
    pub repeat: bool,
}

thread_local! {
    static EVENTS: RefCell<Option<Vec<BuilderEvent>>> = const { RefCell::new(None) };
}

pub fn reset() {
    EVENTS.with_borrow_mut(|slot| *slot = None);
}

pub fn take() -> Vec<BuilderEvent> {
    EVENTS.with_borrow_mut(|slot| std::mem::take(slot.get_or_insert_with(Vec::new)))
}

pub fn consume_key(key: Key) {
    EVENTS.with_borrow_mut(|slot| {
        if let Some(events) = slot {
            events.retain(|event| !(event.kind == "key_down" && event.key == key));
        }
    });
}

pub fn request(kind: &'static str) {
    EVENTS.with_borrow_mut(|slot| {
        if let Some(events) = slot {
            events.push(BuilderEvent {
                kind,
                ..Default::default()
            });
        }
    });
}

pub fn begin_frame() {
    EVENTS.with_borrow_mut(|slot| {
        if let Some(events) = slot {
            // A hidden window can skip Python updates. Preserve the interruption.
            events.retain(|event| {
                matches!(event.kind, "cancel" | "close_request" | "restart_request")
            });
            events.dedup_by_key(|event| event.kind);
        }
    });
}

impl PlatformSdl2 {
    pub(super) fn record_builder_event(&self, event: &SDL_Event) {
        EVENTS.with_borrow_mut(|slot| {
            let Some(events) = slot else { return };
            let mut input = BuilderEvent {
                device: "mouse",
                modifiers: self.key_modifiers as u16,
                ..Default::default()
            };
            // SAFETY: SDL_PollEvent initialized the union, and each branch reads the tagged member.
            unsafe {
                input.timestamp = event.common.timestamp;
                let tag = event.type_ as SDL_EventType;
                match tag {
                    SDL_KEYDOWN | SDL_KEYUP => {
                        input.kind = if tag == SDL_KEYDOWN {
                            "key_down"
                        } else {
                            "key_up"
                        };
                        input.key = event.key.keysym.sym as Key;
                        #[cfg(target_os = "emscripten")]
                        {
                            input.key = super::poll_events::correct_emscripten_key(
                                input.key,
                                event.key.keysym.scancode,
                            );
                        }
                        input.modifiers = event.key.keysym.mod_;
                        input.repeat = event.key.repeat != 0;
                    }
                    SDL_TEXTINPUT | SDL_TEXTEDITING => {
                        let (kind, text) = if tag == SDL_TEXTINPUT {
                            ("text", event.text.text.as_ptr())
                        } else {
                            ("composition", event.edit.text.as_ptr())
                        };
                        input.kind = kind;
                        input.text = CStr::from_ptr(text).to_string_lossy().into_owned();
                    }
                    SDL_MOUSEMOTION if event.motion.which != u32::MAX => {
                        input.kind = "pointer_move";
                        input.x = event.motion.x as f32;
                        input.y = event.motion.y as f32;
                    }
                    SDL_MOUSEBUTTONDOWN | SDL_MOUSEBUTTONUP if event.button.which != u32::MAX => {
                        input.kind = if tag == SDL_MOUSEBUTTONDOWN {
                            "pointer_down"
                        } else {
                            "pointer_up"
                        };
                        input.x = event.button.x as f32;
                        input.y = event.button.y as f32;
                        input.button = mouse_button_to_key(u32::from(event.button.button));
                    }
                    SDL_MOUSEWHEEL if event.wheel.which != u32::MAX => {
                        input.kind = "wheel";
                        let direction = event.wheel.direction as SDL_MouseWheelDirection;
                        let sign = if direction == SDL_MOUSEWHEEL_FLIPPED {
                            -1
                        } else {
                            1
                        };
                        input.dx = event.wheel.x.saturating_mul(sign);
                        input.dy = event.wheel.y.saturating_mul(sign);
                        input.x = event.wheel.mouseX as f32;
                        input.y = event.wheel.mouseY as f32;
                    }
                    SDL_FINGERDOWN | SDL_FINGERMOTION | SDL_FINGERUP
                        if event.tfinger.touchId != -1 =>
                    {
                        input.kind = match tag {
                            SDL_FINGERDOWN => "pointer_down",
                            SDL_FINGERUP => "pointer_up",
                            _ => "pointer_move",
                        };
                        input.device = "touch";
                        input.pointer = (event.tfinger.touchId, event.tfinger.fingerId);
                        let (width, height) = self.window_size();
                        input.x = event.tfinger.x * width as f32;
                        input.y = event.tfinger.y * height as f32;
                        input.button = MOUSE_BUTTON_LEFT;
                    }
                    SDL_WINDOWEVENT
                        if event.window.event as SDL_WindowEventID == SDL_WINDOWEVENT_LEAVE =>
                    {
                        input.kind = "mouse_leave";
                    }
                    SDL_WINDOWEVENT
                        if matches!(
                            event.window.event as SDL_WindowEventID,
                            SDL_WINDOWEVENT_FOCUS_LOST
                                | SDL_WINDOWEVENT_HIDDEN
                                | SDL_WINDOWEVENT_MINIMIZED
                        ) =>
                    {
                        input.kind = "cancel";
                    }
                    _ => return,
                }
            }
            events.push(input);
        });
    }
}
