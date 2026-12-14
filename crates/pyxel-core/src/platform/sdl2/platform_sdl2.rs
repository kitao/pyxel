use std::ffi::{CStr, CString};
#[cfg(any(target_os = "emscripten", test))]
use std::fmt::Write as _;
use std::mem::MaybeUninit;
use std::os::raw::{c_int, c_void};
use std::ptr::{copy_nonoverlapping, null_mut};
use std::slice::from_raw_parts_mut;
use std::sync::atomic::{AtomicU32, Ordering};

use glow::Context;

use super::super::facade::GlProfile;
use super::poll_events::{open_gamepad, GamepadSlot};
// This SDL bridge intentionally uses the generated C names directly.
#[allow(clippy::wildcard_imports)]
use super::sdl2_sys::*;

static AUDIO_DEVICE_ID: AtomicU32 = AtomicU32::new(0);
type AudioCallback = Box<dyn FnMut(&mut [i16])>;

#[cfg(target_os = "emscripten")]
struct MainLoopState<F> {
    callback: F,
    frame_ms: f64,
    last_frame_ms: f64,
    next_frame_ms: f64,
}

#[cfg(any(target_os = "emscripten", test))]
struct MainLoopOwner {
    arg: *mut c_void,
    drop_state: unsafe fn(*mut c_void),
}

#[cfg(any(target_os = "emscripten", test))]
impl MainLoopOwner {
    fn new<T>(state: T) -> Self {
        unsafe fn drop_state<T>(arg: *mut c_void) {
            // SAFETY: new transfers exactly one Box of this concrete state type.
            unsafe { drop(Box::from_raw(arg.cast::<T>())) };
        }
        Self {
            arg: Box::into_raw(Box::new(state)).cast(),
            drop_state: drop_state::<T>,
        }
    }
}

#[cfg(any(target_os = "emscripten", test))]
impl Drop for MainLoopOwner {
    fn drop(&mut self) {
        unsafe { (self.drop_state)(self.arg) };
    }
}

#[cfg(any(target_os = "emscripten", test))]
thread_local! {
    static MAIN_LOOP_OWNER: std::cell::RefCell<Option<std::rc::Rc<MainLoopOwner>>> =
        const { std::cell::RefCell::new(None) };
}

#[cfg(any(target_os = "emscripten", test))]
fn clear_main_loop_owner() {
    // Dropping Python callbacks can reenter the engine; release the slot borrow first.
    let owner = MAIN_LOOP_OWNER.with(|slot| slot.borrow_mut().take());
    drop(owner);
}

pub struct PlatformSdl2 {
    initialized_subsystems: Uint32,
    pub window: *mut SDL_Window,
    pub sdl_gl_context: SDL_GLContext,
    pub gl_context: *mut Context,
    pub audio_device_id: SDL_AudioDeviceID,
    #[cfg(not(target_os = "emscripten"))]
    pub audio_userdata: *mut c_void,
    #[cfg(not(target_os = "emscripten"))]
    audio_subsystem_initialized: bool,
    pub mouse_x: i32,
    pub mouse_y: i32,
    pub key_modifiers: SDL_Keymod,
    pub is_wayland: bool,
    pub gamepads: Vec<GamepadSlot>,
    #[cfg(target_os = "emscripten")]
    pub virtual_gamepad_states: [bool; 10],
    #[cfg(not(target_os = "emscripten"))]
    pub next_update_ms: Option<f64>,
}

impl PlatformSdl2 {
    pub fn new() -> Self {
        Self {
            initialized_subsystems: 0,
            window: null_mut(),
            sdl_gl_context: null_mut(),
            gl_context: null_mut(),
            audio_device_id: 0,
            #[cfg(not(target_os = "emscripten"))]
            audio_userdata: null_mut(),
            #[cfg(not(target_os = "emscripten"))]
            audio_subsystem_initialized: false,
            mouse_x: i32::MIN,
            mouse_y: i32::MIN,
            key_modifiers: KMOD_NONE,
            is_wayland: false,
            gamepads: Vec::new(),
            #[cfg(target_os = "emscripten")]
            virtual_gamepad_states: [false; 10],
            #[cfg(not(target_os = "emscripten"))]
            next_update_ms: None,
        }
    }

    // Lifecycle

    pub fn init(&mut self, headless: bool) {
        if headless {
            unsafe { SDL_Init(0) };
            return;
        }

        let sdl_flags = SDL_INIT_VIDEO | SDL_INIT_GAMECONTROLLER;
        // Prefer Wayland driver on Wayland sessions because bundled SDL2 fails
        // to auto-detect Wayland. Falls back to auto-detection.
        let initialized = if std::env::var("XDG_SESSION_TYPE").is_ok_and(|v| v == "wayland")
            && std::env::var("SDL_VIDEODRIVER").is_err()
        {
            std::env::set_var("SDL_VIDEODRIVER", "wayland");
            let ok = unsafe { SDL_Init(sdl_flags) } >= 0;
            if !ok {
                std::env::remove_var("SDL_VIDEODRIVER");
            }
            ok
        } else {
            false
        };

        if !initialized {
            assert!(
                unsafe { SDL_Init(sdl_flags) } >= 0,
                "Failed to initialize SDL2: {}",
                unsafe { CStr::from_ptr(SDL_GetError()) }.to_string_lossy()
            );
        }

        self.initialized_subsystems = sdl_flags;

        let driver = unsafe { SDL_GetCurrentVideoDriver() };
        self.is_wayland =
            !driver.is_null() && unsafe { CStr::from_ptr(driver) }.to_bytes() == b"wayland";

        self.close_gamepads();
        let num_joysticks = unsafe { SDL_NumJoysticks() };
        self.gamepads.extend((0..num_joysticks).map(open_gamepad));
    }

    #[cfg(not(target_os = "emscripten"))]
    pub fn quit(&mut self) {
        self.close_audio();
        self.close_window();
        unsafe { SDL_Quit() };
        std::process::exit(0);
    }

    #[cfg(target_os = "emscripten")]
    pub fn quit(&mut self) {
        self.pause_audio(true);
    }

    #[cfg(target_os = "emscripten")]
    pub fn stop_main_loop() {
        unsafe { emscripten_cancel_main_loop() };
        clear_main_loop_owner();
    }

    pub fn ticks(&self) -> u32 {
        unsafe { SDL_GetTicks() }
    }

    #[cfg(not(target_os = "emscripten"))]
    pub fn export_browser_file(&self, _filename: &str) {}

    #[cfg(target_os = "emscripten")]
    pub fn export_browser_file(&self, filename: &str) {
        let script = browser_save_script(filename);
        unsafe { emscripten_run_script(script.as_ptr()) };
    }

    // Window

    pub fn init_window(&mut self, title: &str, width: u32, height: u32) {
        let title = window_title_c_string(title);
        unsafe {
            self.window = SDL_CreateWindow(
                title.as_ptr(),
                SDL_WINDOWPOS_UNDEFINED_MASK as i32,
                SDL_WINDOWPOS_UNDEFINED_MASK as i32,
                width as i32,
                height as i32,
                (SDL_WINDOW_OPENGL as Uint32) | (SDL_WINDOW_RESIZABLE as Uint32),
            );
            assert!(
                !self.window.is_null(),
                "Failed to create window: {}",
                CStr::from_ptr(SDL_GetError()).to_string_lossy()
            );

            SDL_SetHint(
                SDL_HINT_MOUSE_FOCUS_CLICKTHROUGH.as_ptr().cast(),
                c"1".as_ptr(),
            );

            // Try OpenGL 2.1, fall back to OpenGL ES 2.0
            SDL_GL_SetAttribute(
                SDL_GL_CONTEXT_PROFILE_MASK,
                SDL_GL_CONTEXT_PROFILE_CORE as i32,
            );
            SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
            SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 1);

            self.sdl_gl_context = SDL_GL_CreateContext(self.window);
            if self.sdl_gl_context.is_null() {
                SDL_GL_SetAttribute(
                    SDL_GL_CONTEXT_PROFILE_MASK,
                    SDL_GL_CONTEXT_PROFILE_ES as i32,
                );
                SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 2);
                SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 0);
                self.sdl_gl_context = SDL_GL_CreateContext(self.window);
                assert!(
                    !self.sdl_gl_context.is_null(),
                    "Failed to create OpenGL context: {}",
                    CStr::from_ptr(SDL_GetError()).to_string_lossy()
                );
            }

            self.gl_context = Box::into_raw(Box::new(Context::from_loader_function(|s| {
                SDL_GL_GetProcAddress(s.as_ptr().cast()).cast_const()
            })));

            // Grab input focus, which CLI-launched windows don't reliably get on their own
            #[cfg(not(target_os = "emscripten"))]
            SDL_RaiseWindow(self.window);
        }
    }

    fn close_window(&mut self) {
        release_window_resources(
            &mut self.gl_context,
            &mut self.sdl_gl_context,
            &mut self.window,
            |context| {
                // SAFETY: init_window created this Box and transferred its
                // ownership to gl_context exactly once.
                unsafe { drop(Box::from_raw(context)) };
            },
            |context| unsafe { SDL_GL_DeleteContext(context) },
            |window| unsafe { SDL_DestroyWindow(window) },
        );
    }

    pub fn window_pos(&self) -> (i32, i32) {
        let (mut x, mut y) = (0, 0);
        unsafe { SDL_GetWindowPosition(self.window, &raw mut x, &raw mut y) };
        (x, y)
    }

    pub fn set_window_pos(&mut self, x: i32, y: i32) {
        unsafe { SDL_SetWindowPosition(self.window, x, y) };
    }

    pub fn window_size(&self) -> (u32, u32) {
        let (mut w, mut h) = (0i32, 0i32);
        unsafe { SDL_GetWindowSize(self.window, &raw mut w, &raw mut h) };
        (w as u32, h as u32)
    }

    pub fn set_window_size(&mut self, width: u32, height: u32) {
        unsafe { SDL_SetWindowSize(self.window, width as i32, height as i32) };
    }

    pub fn set_window_title(&mut self, title: &str) {
        let title = window_title_c_string(title);
        unsafe { SDL_SetWindowTitle(self.window, title.as_ptr()) };
    }

    pub fn set_window_icon(&mut self, width: u32, height: u32, rgba: &[u8]) {
        unsafe {
            let surface = SDL_CreateRGBSurfaceWithFormat(
                0,
                width as i32,
                height as i32,
                32,
                SDL_PIXELFORMAT_RGBA32 as Uint32,
            );
            assert!(!surface.is_null(), "Failed to create icon surface");

            let pixels = (*surface).pixels.cast::<u8>();
            let size = (height * (*surface).pitch as u32) as usize;
            assert!(rgba.len() >= size, "RGBA buffer too small for icon");
            copy_nonoverlapping(rgba.as_ptr(), pixels, size);

            SDL_SetWindowIcon(self.window, surface);
            SDL_FreeSurface(surface);
        }
    }

    pub fn is_fullscreen(&self) -> bool {
        let flags = unsafe { SDL_GetWindowFlags(self.window) };
        flags & SDL_WINDOW_FULLSCREEN as Uint32 != 0
    }

    pub fn set_fullscreen(&mut self, enabled: bool) {
        let flag = if enabled {
            SDL_WINDOW_FULLSCREEN_DESKTOP as Uint32
        } else {
            0
        };
        unsafe { SDL_SetWindowFullscreen(self.window, flag) };
    }

    pub fn set_mouse_pos(&mut self, x: i32, y: i32) {
        unsafe { SDL_WarpMouseInWindow(self.window, x, y) };
    }

    pub fn set_mouse_visible(&mut self, visible: bool) {
        let toggle = if visible { SDL_ENABLE } else { SDL_DISABLE } as i32;
        unsafe { SDL_ShowCursor(toggle) };
    }

    pub fn display_size(&self) -> (u32, u32) {
        let mut mode = MaybeUninit::<SDL_DisplayMode>::uninit();
        assert!(
            unsafe { SDL_GetCurrentDisplayMode(0, mode.as_mut_ptr()) } == 0,
            "Failed to get display size"
        );
        let mode = unsafe { mode.assume_init() };
        (mode.w as u32, mode.h as u32)
    }

    // Audio

    pub fn start_audio<F: FnMut(&mut [i16]) + 'static>(
        &mut self,
        sample_rate: u32,
        buffer_size: u32,
        callback: F,
    ) {
        #[cfg(not(target_os = "emscripten"))]
        self.close_audio();

        // Keep browser audio alive across Pyxel Web resets, but reopen native
        // devices so each launch gets a fresh stream renderer.
        if let Some(saved_id) = saved_audio_device_id_for_start() {
            self.audio_device_id = saved_id;
            self.pause_audio(false);
            return;
        }

        if unsafe { SDL_InitSubSystem(SDL_INIT_AUDIO) } < 0 {
            println!("Failed to initialize audio device");
            return;
        }
        #[cfg(not(target_os = "emscripten"))]
        {
            self.audio_subsystem_initialized = true;
        }

        let userdata =
            Box::into_raw(Box::new(Box::new(callback) as AudioCallback)).cast::<c_void>();
        let desired = SDL_AudioSpec {
            freq: sample_rate as i32,
            format: AUDIO_S16 as u16,
            channels: 1,
            silence: 0,
            samples: buffer_size as u16,
            padding: 0,
            size: 0,
            callback: Some(audio_callback),
            userdata,
        };

        let mut obtained = MaybeUninit::uninit();
        self.audio_device_id = unsafe {
            SDL_OpenAudioDevice(null_mut(), 0, &raw const desired, obtained.as_mut_ptr(), 0)
        };
        if self.audio_device_id == 0 {
            // SAFETY: SDL rejected the device and therefore never retained or
            // invoked userdata; reclaim the Box created immediately above.
            unsafe { drop(Box::from_raw(userdata.cast::<AudioCallback>())) };
            unsafe { SDL_QuitSubSystem(SDL_INIT_AUDIO) };
            #[cfg(not(target_os = "emscripten"))]
            {
                self.audio_subsystem_initialized = false;
            }
            println!("Failed to initialize audio device");
            return;
        }

        #[cfg(not(target_os = "emscripten"))]
        {
            self.audio_userdata = userdata;
        }
        AUDIO_DEVICE_ID.store(self.audio_device_id, Ordering::Relaxed);
        self.pause_audio(false);
    }

    #[cfg(not(target_os = "emscripten"))]
    pub fn close_audio(&mut self) {
        if self.audio_device_id != 0 {
            self.pause_audio(true);
            unsafe { SDL_CloseAudioDevice(self.audio_device_id) };
            if AUDIO_DEVICE_ID.load(Ordering::Relaxed) == self.audio_device_id {
                AUDIO_DEVICE_ID.store(0, Ordering::Relaxed);
            }
            self.audio_device_id = 0;
        }

        if !self.audio_userdata.is_null() {
            // SAFETY: SDL_CloseAudioDevice above has quiesced the callback, and
            // audio_userdata is the still-owned Box pointer from start_audio.
            unsafe { drop(Box::from_raw(self.audio_userdata.cast::<AudioCallback>())) };
            self.audio_userdata = null_mut();
        }

        if self.audio_subsystem_initialized {
            unsafe { SDL_QuitSubSystem(SDL_INIT_AUDIO) };
            self.audio_subsystem_initialized = false;
        }
    }

    pub fn pause_audio(&mut self, paused: bool) {
        if self.audio_device_id != 0 {
            unsafe { SDL_PauseAudioDevice(self.audio_device_id, paused as i32) };
        }
    }

    pub fn lock_audio(&self) {
        if self.audio_device_id != 0 {
            unsafe { SDL_LockAudioDevice(self.audio_device_id) };
        }
    }

    pub fn unlock_audio(&self) {
        if self.audio_device_id != 0 {
            unsafe { SDL_UnlockAudioDevice(self.audio_device_id) };
        }
    }

    // Frame

    #[cfg(not(target_os = "emscripten"))]
    pub fn run_frame_loop<F: FnMut(f32)>(fps: u32, mut callback: F) {
        let frame_ms = 1000.0 / f64::from(fps);
        let mut next_frame_ms = unsafe { SDL_GetTicks64() } as f64;
        let mut last_frame_ms = next_frame_ms;

        loop {
            // Busy-wait with short sleeps until the next frame time
            loop {
                let remaining_ms = next_frame_ms - unsafe { SDL_GetTicks64() } as f64;
                if remaining_ms <= 0.0 {
                    break;
                }
                unsafe { SDL_Delay((remaining_ms as u32 / 2).max(1)) };
            }

            callback((next_frame_ms - last_frame_ms) as f32);
            super::super::facade::swap_window();
            last_frame_ms = next_frame_ms;

            let ticks = unsafe { SDL_GetTicks64() } as f64;
            next_frame_ms = next_frame_time(next_frame_ms, frame_ms, ticks);
        }
    }

    #[cfg(target_os = "emscripten")]
    pub fn run_frame_loop<F: FnMut(f32)>(fps: u32, callback: F) {
        // Drive the loop with requestAnimationFrame (fps = 0); browsers keep
        // rAF running in contexts where they throttle timers to 1 Hz.
        let now_ms = unsafe { emscripten_get_now() };
        let owner = std::rc::Rc::new(MainLoopOwner::new(MainLoopState {
            callback,
            frame_ms: 1000.0 / f64::from(fps),
            last_frame_ms: now_ms,
            next_frame_ms: now_ms,
        }));
        let arg = owner.arg;
        let previous = MAIN_LOOP_OWNER.with(|slot| slot.borrow_mut().replace(owner));
        drop(previous);
        unsafe {
            emscripten_set_main_loop_arg(main_loop_callback::<F>, arg, 0, 1);
        }
    }

    #[cfg(not(target_os = "emscripten"))]
    pub fn step_frame(&mut self, fps: u32) {
        let frame_ms = 1000.0 / f64::from(fps);
        let next_frame_ms = self
            .next_update_ms
            .unwrap_or(unsafe { SDL_GetTicks64() } as f64);

        // Busy-wait with short sleeps until the next frame time
        loop {
            let remaining_ms = next_frame_ms - unsafe { SDL_GetTicks64() } as f64;
            if remaining_ms <= 0.0 {
                break;
            }
            unsafe { SDL_Delay((remaining_ms as u32 / 2).max(1)) };
        }

        self.swap_window();

        let ticks = unsafe { SDL_GetTicks64() } as f64;
        self.next_update_ms = Some(next_frame_time(next_frame_ms, frame_ms, ticks));
    }

    #[cfg(target_os = "emscripten")]
    pub fn step_frame(&mut self, _fps: u32) {
        panic!("pyxel.flip is not supported on Pyxel Web");
    }

    // OpenGL

    pub fn gl_profile(&self) -> GlProfile {
        let mut value = 0i32;
        unsafe { SDL_GL_GetAttribute(SDL_GL_CONTEXT_PROFILE_MASK, &raw mut value) };

        if value & SDL_GL_CONTEXT_PROFILE_CORE as i32 != 0 {
            GlProfile::Gl
        } else if value & SDL_GL_CONTEXT_PROFILE_ES as i32 != 0 {
            GlProfile::Gles
        } else {
            GlProfile::None
        }
    }

    #[cfg(not(target_os = "emscripten"))]
    pub fn swap_window(&self) {
        if !self.window.is_null() {
            unsafe { SDL_GL_SwapWindow(self.window) };
        }
    }

    pub fn with_gl_context<T>(&mut self, f: impl FnOnce(&mut Context) -> T) -> T {
        // SAFETY: init_window creates one boxed Context owned by this platform;
        // the closure keeps the mutable reference within the platform borrow.
        unsafe { f(&mut *self.gl_context) }
    }
}

impl Drop for PlatformSdl2 {
    fn drop(&mut self) {
        self.close_gamepads();
        #[cfg(not(target_os = "emscripten"))]
        self.close_audio();
        self.close_window();
        // Each platform releases only the video/input references it acquired.
        // Browser audio has its own retained device lifetime.
        if self.initialized_subsystems != 0 {
            unsafe { SDL_QuitSubSystem(self.initialized_subsystems) };
        }
    }
}

fn next_frame_time(scheduled_ms: f64, frame_ms: f64, now_ms: f64) -> f64 {
    let next = scheduled_ms + frame_ms;
    if next > now_ms {
        return next;
    }

    // Skip missed frames in one step without shifting the original schedule.
    // At high frame rates a frame can be smaller than one clock ULP.
    let missed = ((now_ms - scheduled_ms) / frame_ms).floor();
    let next = scheduled_ms + (missed + 1.0) * frame_ms;
    if next > now_ms {
        next
    } else {
        (next + frame_ms).max(now_ms.next_up())
    }
}

// Frames may run up to half a frame early to tolerate callback timing jitter.
#[cfg(any(target_os = "emscripten", test))]
fn advance_frame_schedule(
    now_ms: f64,
    frame_ms: f64,
    last_frame_ms: &mut f64,
    next_frame_ms: &mut f64,
) -> Option<f32> {
    if now_ms < *next_frame_ms - frame_ms / 2.0 {
        return None;
    }

    let delta_ms = (*next_frame_ms - *last_frame_ms) as f32;
    *last_frame_ms = *next_frame_ms;
    *next_frame_ms = next_frame_time(*next_frame_ms, frame_ms, now_ms);
    Some(delta_ms)
}

#[cfg(any(target_os = "emscripten", test))]
fn browser_save_script(filename: &str) -> CString {
    let mut quoted_filename = String::from("\"");

    for c in filename.chars() {
        match c {
            '"' => quoted_filename.push_str("\\\""),
            '\\' => quoted_filename.push_str("\\\\"),
            '\n' => quoted_filename.push_str("\\n"),
            '\r' => quoted_filename.push_str("\\r"),
            '\t' => quoted_filename.push_str("\\t"),
            '\u{08}' => quoted_filename.push_str("\\b"),
            '\u{0c}' => quoted_filename.push_str("\\f"),
            '\u{2028}' => quoted_filename.push_str("\\u2028"),
            '\u{2029}' => quoted_filename.push_str("\\u2029"),
            '\0'..='\u{1f}' => write!(&mut quoted_filename, "\\u{:04x}", c as u32)
                .expect("writing to String cannot fail"),
            _ => quoted_filename.push(c),
        }
    }

    quoted_filename.push('"');
    CString::new(format!("_savePyxelFile({quoted_filename});"))
        .expect("browser save script is built from escaped filename text")
}

fn window_title_c_string(title: &str) -> CString {
    let title = title.replace('\0', " ");
    CString::new(title).expect("window title NUL bytes are replaced")
}

fn release_window_resources<DropGlowContext, DeleteSdlContext, DestroyWindow>(
    gl_context: &mut *mut Context,
    sdl_gl_context: &mut SDL_GLContext,
    window: &mut *mut SDL_Window,
    mut drop_glow_context: DropGlowContext,
    mut delete_sdl_context: DeleteSdlContext,
    mut destroy_window: DestroyWindow,
) where
    DropGlowContext: FnMut(*mut Context),
    DeleteSdlContext: FnMut(SDL_GLContext),
    DestroyWindow: FnMut(*mut SDL_Window),
{
    let gl_context = std::mem::replace(gl_context, null_mut());
    if !gl_context.is_null() {
        drop_glow_context(gl_context);
    }

    let sdl_gl_context = std::mem::replace(sdl_gl_context, null_mut());
    if !sdl_gl_context.is_null() {
        delete_sdl_context(sdl_gl_context);
    }

    let window = std::mem::replace(window, null_mut());
    if !window.is_null() {
        destroy_window(window);
    }
}

#[cfg(target_os = "emscripten")]
extern "C" {
    fn emscripten_run_script(script: *const std::os::raw::c_char);
    fn emscripten_set_main_loop_arg(
        func: unsafe extern "C" fn(*mut c_void),
        arg: *mut c_void,
        fps: c_int,
        simulate_infinite_loop: c_int,
    );
    fn emscripten_cancel_main_loop();
    fn emscripten_get_now() -> f64;
}

#[cfg(target_os = "emscripten")]
unsafe extern "C" fn main_loop_callback<F: FnMut(f32)>(arg: *mut c_void) {
    // Emscripten cancels queued runners by generation before calling this function.
    // Keep the current state alive if the callback quits or replaces its own loop.
    let owner = MAIN_LOOP_OWNER.with(|slot| {
        slot.borrow()
            .as_ref()
            .filter(|owner| owner.arg == arg)
            .cloned()
    });
    let Some(_owner) = owner else {
        return;
    };
    // SAFETY: this loop registered the concrete F, and _owner retains its Box.
    let state = &mut *arg.cast::<MainLoopState<F>>();
    let now_ms = emscripten_get_now();
    if let Some(delta_ms) = advance_frame_schedule(
        now_ms,
        state.frame_ms,
        &mut state.last_frame_ms,
        &mut state.next_frame_ms,
    ) {
        (state.callback)(delta_ms);
    }
}

extern "C" fn audio_callback(userdata: *mut c_void, stream: *mut u8, len: c_int) {
    // SAFETY: start_audio passes its boxed callback as userdata and keeps it
    // alive until SDL_CloseAudioDevice has stopped callbacks. AUDIO_S16 makes
    // stream i16-aligned, len is a non-negative byte count, and SDL gives this
    // callback exclusive access to the buffer for the duration of the call.
    let callback = unsafe { &mut *userdata.cast::<AudioCallback>() };
    #[allow(clippy::cast_ptr_alignment)] // SDL supplies the S16 alignment described above.
    let stream = unsafe { from_raw_parts_mut(stream.cast::<i16>(), len as usize / 2) };
    (*callback)(stream);
}

#[cfg(target_os = "emscripten")]
fn saved_audio_device_id_for_start() -> Option<SDL_AudioDeviceID> {
    let saved_id = AUDIO_DEVICE_ID.load(Ordering::Relaxed);
    (saved_id != 0).then_some(saved_id)
}

#[cfg(not(target_os = "emscripten"))]
fn saved_audio_device_id_for_start() -> Option<SDL_AudioDeviceID> {
    AUDIO_DEVICE_ID.store(0, Ordering::Relaxed);
    None
}

#[cfg(test)]
mod tests {
    use std::cell::RefCell;
    use std::ffi::c_void;
    use std::ptr::NonNull;
    #[cfg(not(target_os = "emscripten"))]
    use std::sync::atomic::Ordering;

    use glow::Context;

    use super::{
        advance_frame_schedule, browser_save_script, next_frame_time, release_window_resources,
        window_title_c_string, SDL_Window,
    };
    #[cfg(not(target_os = "emscripten"))]
    use super::{saved_audio_device_id_for_start, AUDIO_DEVICE_ID};

    #[test]
    fn test_main_loop_owner_defers_active_callback_release() {
        use std::cell::Cell;
        use std::rc::Rc;

        struct CallbackDrop(Rc<Cell<u32>>);
        impl Drop for CallbackDrop {
            fn drop(&mut self) {
                self.0.set(self.0.get() + 1);
            }
        }
        let drops = Rc::new(Cell::new(0));
        let owner = Rc::new(super::MainLoopOwner::new(CallbackDrop(drops.clone())));
        let active_callback = owner.clone();
        super::MAIN_LOOP_OWNER.with(|slot| *slot.borrow_mut() = Some(owner));
        super::clear_main_loop_owner();
        super::clear_main_loop_owner();
        assert_eq!(drops.get(), 0);
        drop(active_callback);
        assert_eq!(drops.get(), 1);

        let owner = Rc::new(super::MainLoopOwner::new(CallbackDrop(drops.clone())));
        super::MAIN_LOOP_OWNER.with(|slot| *slot.borrow_mut() = Some(owner));
        super::clear_main_loop_owner();
        assert_eq!(drops.get(), 2);
    }

    #[test]
    fn test_browser_save_script_escapes_filename_as_javascript_string() {
        let script = browser_save_script(
            "quote'and\n\"slash\\\0\r\t\u{08}\u{0c}\u{1f}\u{2028}\u{2029}.pyxres",
        );
        assert_eq!(
            script.to_str().unwrap(),
            r#"_savePyxelFile("quote'and\n\"slash\\\u0000\r\t\b\f\u001f\u2028\u2029.pyxres");"#
        );
    }

    #[test]
    fn test_window_title_c_string_replaces_nul_bytes() {
        let title = window_title_c_string("Py\0xel");
        assert_eq!(title.to_str().unwrap(), "Py xel");
    }

    #[test]
    fn test_release_window_resources_uses_dependency_order_once() {
        let original_glow_context = NonNull::<Context>::dangling().as_ptr();
        let original_sdl_context = NonNull::<c_void>::dangling().as_ptr();
        let original_window = NonNull::<SDL_Window>::dangling().as_ptr();
        let mut glow_context = original_glow_context;
        let mut sdl_context = original_sdl_context;
        let mut window = original_window;
        let actions = RefCell::new(Vec::new());

        release_window_resources(
            &mut glow_context,
            &mut sdl_context,
            &mut window,
            |context| {
                assert_eq!(context, original_glow_context);
                actions.borrow_mut().push("drop_glow_context");
            },
            |context| {
                assert_eq!(context, original_sdl_context);
                actions.borrow_mut().push("delete_sdl_context");
            },
            |window| {
                assert_eq!(window, original_window);
                actions.borrow_mut().push("destroy_window");
            },
        );

        assert_eq!(
            *actions.borrow(),
            ["drop_glow_context", "delete_sdl_context", "destroy_window"]
        );
        assert!(glow_context.is_null());
        assert!(sdl_context.is_null());
        assert!(window.is_null());

        release_window_resources(
            &mut glow_context,
            &mut sdl_context,
            &mut window,
            |_| actions.borrow_mut().push("drop_glow_context"),
            |_| actions.borrow_mut().push("delete_sdl_context"),
            |_| actions.borrow_mut().push("destroy_window"),
        );
        assert_eq!(actions.borrow().len(), 3);
    }

    #[cfg(not(target_os = "emscripten"))]
    #[test]
    fn test_platform_replacement_balances_its_subsystem_reference() {
        // The timer subsystem avoids a real window, audio device and the event
        // queue used by other tests. Retain one reference owned by another caller.
        unsafe { assert_eq!(super::SDL_InitSubSystem(super::SDL_INIT_TIMER), 0) };
        let acquire = || {
            unsafe { assert_eq!(super::SDL_InitSubSystem(super::SDL_INIT_TIMER), 0) };
            let mut platform = super::PlatformSdl2::new();
            platform.initialized_subsystems = super::SDL_INIT_TIMER;
            platform
        };
        let mut current = acquire();
        for _ in 0..300 {
            // facade::init acquires the new platform before dropping the old one.
            current = acquire();
        }
        drop(current);
        unsafe {
            assert_ne!(super::SDL_WasInit(super::SDL_INIT_TIMER), 0);
            super::SDL_QuitSubSystem(super::SDL_INIT_TIMER);
            assert_eq!(super::SDL_WasInit(super::SDL_INIT_TIMER), 0);
        }
    }

    #[cfg(not(target_os = "emscripten"))]
    #[test]
    fn test_native_audio_start_does_not_reuse_saved_device() {
        AUDIO_DEVICE_ID.store(42, Ordering::Relaxed);
        assert_eq!(saved_audio_device_id_for_start(), None);
        assert_eq!(AUDIO_DEVICE_ID.load(Ordering::Relaxed), 0);
    }

    #[test]
    fn test_next_frame_time_keeps_phase_after_a_pause() {
        assert_eq!(next_frame_time(5.0, 10.0, 4.0), 15.0);
        assert_eq!(next_frame_time(5.0, 10.0, 15.0), 25.0);
        assert_eq!(next_frame_time(5.0, 10.0, 86_400_002.0), 86_400_005.0);
    }

    #[test]
    fn test_next_frame_time_advances_when_adding_one_frame_rounds_down() {
        let now = f64::from(1_u32 << 31);
        let frame = 1000.0 / f64::from(u32::MAX);
        assert_eq!(now + frame, now);
        assert_eq!(next_frame_time(now, frame, now), now.next_up());
    }

    #[test]
    fn test_advance_frame_schedule_runs_first_frame_immediately() {
        let mut last = 100.0;
        let mut next = 100.0;
        let delta = advance_frame_schedule(100.0, 33.0, &mut last, &mut next);
        assert_eq!(delta, Some(0.0));
        assert_eq!(last, 100.0);
        assert_eq!(next, 133.0);
    }

    #[test]
    fn test_advance_frame_schedule_waits_outside_tolerance() {
        let mut last = 0.0;
        let mut next = 33.0;
        // More than half a frame before the scheduled time is too early.
        let delta = advance_frame_schedule(16.0, 33.0, &mut last, &mut next);
        assert_eq!(delta, None);
        assert_eq!(last, 0.0);
        assert_eq!(next, 33.0);
    }

    #[test]
    fn test_advance_frame_schedule_runs_at_half_frame_tolerance() {
        let mut last = 0.0;
        let mut next = 33.0;
        let delta = advance_frame_schedule(16.5, 33.0, &mut last, &mut next);
        assert_eq!(delta, Some(33.0));
        assert_eq!(last, 33.0);
        assert_eq!(next, 66.0);
    }

    #[test]
    fn test_advance_frame_schedule_reports_missed_frames_in_delta() {
        let mut last = 0.0;
        let mut next = 33.0;

        // Two scheduled frames were missed; the schedule realigns past `now`
        // and the following delta covers the gap for the core catch-up path.
        assert_eq!(
            advance_frame_schedule(100.0, 33.0, &mut last, &mut next),
            Some(33.0)
        );
        assert_eq!(last, 33.0);
        assert_eq!(next, 132.0);

        assert_eq!(
            advance_frame_schedule(next, 33.0, &mut last, &mut next),
            Some(99.0)
        );
    }

    #[test]
    fn test_advance_frame_schedule_matched_refresh_runs_every_callback() {
        // 60 fps on a 60 Hz display with a truncated-millisecond clock must
        // not drop frames.
        let frame_ms = 1000.0 / 60.0;
        let mut last = 0.0;
        let mut next = 0.0;
        let mut frames = 0;

        for i in 0..60 {
            let now = (i as f64 * frame_ms).floor();
            if advance_frame_schedule(now, frame_ms, &mut last, &mut next).is_some() {
                frames += 1;
            }
        }

        assert_eq!(frames, 60);
    }

    #[test]
    fn test_advance_frame_schedule_halves_rate_on_double_refresh() {
        // 30 fps on a 60 Hz display runs every second callback once the
        // schedule is in steady state.
        let frame_ms = 1000.0 / 30.0;
        let raf_ms = 1000.0 / 60.0;
        let mut last = 0.0;
        let mut next = frame_ms;
        let mut frames = 0;

        for i in 1..=60 {
            let now = i as f64 * raf_ms + 1.0;
            if advance_frame_schedule(now, frame_ms, &mut last, &mut next).is_some() {
                frames += 1;
            }
        }

        assert_eq!(frames, 30);
    }
}
