pub mod key;

mod event;
mod facade;
#[cfg(any(feature = "sdl2_dynamic", feature = "sdl2_static"))]
mod sdl2;

pub use event::Event;
#[cfg(not(target_os = "emscripten"))]
pub use facade::close_audio;
#[cfg(target_os = "emscripten")]
pub use facade::stop_main_loop;
pub use facade::{
    display_size, export_browser_file, gl_profile, init, init_window, invalidate_mouse_pos,
    is_fullscreen, is_sigint_received, lock_audio, pause_audio, poll_events, quit, run_frame_loop,
    set_fullscreen, set_mouse_pos, set_mouse_visible, set_window_icon, set_window_pos,
    set_window_size, set_window_title, start_audio, step_frame, ticks, unlock_audio, window_pos,
    window_size, with_gl_context, GlProfile,
};
pub(crate) use sdl2::builder_input;
