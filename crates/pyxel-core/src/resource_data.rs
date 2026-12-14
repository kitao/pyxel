use serde::{Deserialize, Serialize};

use crate::image::{Color, Image, RcImage};
use crate::music::{Music, RcMusic};
use crate::pyxel::{self, Pyxel};
use crate::settings::RESOURCE_FORMAT_VERSION;
use crate::sound::{RcSound, Sound, SoundEffect, SoundNote, SoundSpeed, SoundTone, SoundVolume};
use crate::tilemap::{ImageSource, ImageTileCoord, RcTilemap, Tilemap};
use crate::utils::{compress_vec2, expand_vec2, trim_empty_vec};

#[derive(Clone, Serialize, Deserialize)]
struct ImageData {
    width: u32,
    height: u32,
    data: Vec<Vec<Color>>,
}

impl ImageData {
    fn from_image(image: &RcImage) -> Self {
        let image = rc_ref!(image);
        let width = image.width();
        let height = image.height();

        let data: Vec<Vec<_>> = image
            .canvas
            .data
            .chunks(width as usize)
            .map(<[Color]>::to_vec)
            .collect();
        let data = compress_vec2(&data);

        Self {
            width,
            height,
            data,
        }
    }

    fn to_image(&self) -> RcImage {
        let data = expand_vec2(&self.data, self.height as usize, self.width as usize);
        let image = Image::new(self.width, self.height);
        for (pixel, &value) in rc_mut!(image).canvas.data.iter_mut().zip(data) {
            *pixel = value;
        }
        image
    }

    fn validate(&self, index: usize) -> Result<(), String> {
        validate_grid("images", index, self.width, self.height, &self.data, 1)
    }
}

#[derive(Clone, Serialize, Deserialize)]
struct TilemapData {
    width: u32,
    height: u32,
    imgsrc: u32,
    data: Vec<Vec<ImageTileCoord>>,
}

impl TilemapData {
    fn from_tilemap(tilemap: &RcTilemap) -> Self {
        let tilemap = rc_ref!(tilemap);
        let width = tilemap.width();
        let height = tilemap.height();
        let imgsrc = match &tilemap.imgsrc {
            ImageSource::Index(value) => *value,
            ImageSource::Image(_) => 0,
        };

        let data: Vec<Vec<_>> = tilemap
            .canvas
            .data
            .chunks(width as usize)
            .map(|row| row.iter().flat_map(|(tx, ty)| [*tx, *ty]).collect())
            .collect();
        let data = compress_vec2(&data);

        Self {
            width,
            height,
            imgsrc,
            data,
        }
    }

    fn to_tilemap(&self) -> RcTilemap {
        let mut coords = expand_vec2(&self.data, self.height as usize, (self.width * 2) as usize);
        let tilemap = Tilemap::new(self.width, self.height, ImageSource::Index(self.imgsrc));
        for tile in &mut rc_mut!(tilemap).canvas.data {
            *tile = (*coords.next().unwrap(), *coords.next().unwrap());
        }
        tilemap
    }

    fn validate(&self, index: usize, image_count: usize) -> Result<(), String> {
        validate_grid("tilemaps", index, self.width, self.height, &self.data, 2)?;
        self.validate_imgsrc(index, image_count)
    }

    fn validate_imgsrc(&self, index: usize, image_count: usize) -> Result<(), String> {
        if self.imgsrc as usize >= image_count {
            return Err(format!(
                "Invalid resource data: tilemaps[{index}].imgsrc {} is out of range 0..{image_count}",
                self.imgsrc
            ));
        }
        Ok(())
    }
}

#[derive(Clone, Serialize, Deserialize)]
struct SoundData {
    notes: Vec<SoundNote>,
    tones: Vec<SoundTone>,
    volumes: Vec<SoundVolume>,
    effects: Vec<SoundEffect>,
    speed: SoundSpeed,
}

impl SoundData {
    fn from_sound(sound: &RcSound) -> Self {
        let sound = audio_ref!(sound);
        Self {
            notes: sound.notes.clone(),
            tones: sound.tones.clone(),
            volumes: sound.volumes.clone(),
            effects: sound.effects.clone(),
            speed: sound.speed,
        }
    }

    fn to_sound(&self) -> RcSound {
        let rc = Sound::new();
        let mut sound = audio_mut!(rc);
        sound.notes.clone_from(&self.notes);
        sound.tones.clone_from(&self.tones);
        sound.volumes.clone_from(&self.volumes);
        sound.effects.clone_from(&self.effects);
        sound.speed = self.speed;
        drop(sound);
        rc
    }

    fn validate(&self, index: usize) -> Result<(), String> {
        Sound::validate_speed(self.speed).map_err(|_| {
            format!("Invalid resource data: sounds[{index}].speed must be greater than 0")
        })
    }
}

#[derive(Clone, Serialize, Deserialize)]
struct MusicData {
    seqs: Vec<Vec<u32>>,
}

impl MusicData {
    fn from_music(music: &RcMusic) -> Self {
        let music = audio_ref!(music);
        let seqs = trim_empty_vec(&music.seqs);
        Self { seqs }
    }

    fn to_music(&self) -> RcMusic {
        let rc = Music::new();
        audio_mut!(rc).seqs = trim_empty_vec(&self.seqs);
        rc
    }
}

#[derive(Clone, Serialize, Deserialize)]
pub struct ResourceData {
    pub format_version: u32,
    images: Vec<ImageData>,
    tilemaps: Vec<TilemapData>,
    sounds: Vec<SoundData>,
    musics: Vec<MusicData>,
}

impl ResourceData {
    pub fn from_toml(toml_text: &str) -> Result<Self, String> {
        // Report an unsupported version even if the body uses unfamiliar syntax.
        let (table, errors) = toml::de::DeTable::parse_recoverable(toml_text);
        let format_version = table
            .get_ref()
            .get("format_version")
            .and_then(|value| value.get_ref().as_integer())
            .and_then(|version| i64::from_str_radix(version.as_str(), version.radix()).ok())
            .and_then(|version| u32::try_from(version).ok())
            .ok_or_else(|| "Failed to parse resource format version".to_string())?;
        if format_version > RESOURCE_FORMAT_VERSION {
            return Err(format!(
                "Unsupported resource format version '{format_version}'"
            ));
        }
        if !errors.is_empty() {
            return Err("Failed to parse resource data".to_string());
        }

        Self::deserialize(toml::de::Deserializer::from(table))
            .map_err(|_| "Failed to parse resource data".to_string())
    }

    pub fn from_runtime(
        _pyxel: &Pyxel,
        exclude_images: bool,
        exclude_tilemaps: bool,
        exclude_sounds: bool,
        exclude_musics: bool,
    ) -> Self {
        Self {
            format_version: 1, // Write as the oldest format version for backward compatibility
            images: if exclude_images {
                Vec::new()
            } else {
                pyxel::images().iter().map(ImageData::from_image).collect()
            },
            tilemaps: if exclude_tilemaps {
                Vec::new()
            } else {
                pyxel::tilemaps()
                    .iter()
                    .map(TilemapData::from_tilemap)
                    .collect()
            },
            sounds: if exclude_sounds {
                Vec::new()
            } else {
                pyxel::sounds().iter().map(SoundData::from_sound).collect()
            },
            musics: if exclude_musics {
                Vec::new()
            } else {
                pyxel::musics().iter().map(MusicData::from_music).collect()
            },
        }
    }

    pub fn to_runtime(
        &self,
        _pyxel: &Pyxel,
        exclude_images: bool,
        exclude_tilemaps: bool,
        exclude_sounds: bool,
        exclude_musics: bool,
    ) -> Result<(), String> {
        // A failure in any selected bank must leave all live banks unchanged.
        if !exclude_images {
            for (index, image) in self.images.iter().enumerate() {
                image.validate(index)?;
            }
        }

        let image_count = if !exclude_images && !self.images.is_empty() {
            self.images.len()
        } else {
            pyxel::images().len()
        };
        if !exclude_tilemaps {
            for (index, tilemap) in self.tilemaps.iter().enumerate() {
                tilemap.validate(index, image_count)?;
            }
        }

        if !exclude_sounds {
            for (index, sound) in self.sounds.iter().enumerate() {
                sound.validate(index)?;
            }
        }

        let images = (!exclude_images && !self.images.is_empty())
            .then(|| self.images.iter().map(ImageData::to_image).collect());
        let tilemaps = (!exclude_tilemaps && !self.tilemaps.is_empty())
            .then(|| self.tilemaps.iter().map(TilemapData::to_tilemap).collect());
        let sounds = (!exclude_sounds && !self.sounds.is_empty())
            .then(|| self.sounds.iter().map(SoundData::to_sound).collect());
        let musics = (!exclude_musics && !self.musics.is_empty())
            .then(|| self.musics.iter().map(MusicData::to_music).collect());

        macro_rules! restore {
            ($data:expr, $accessor:expr) => {
                if let Some(data) = $data {
                    *$accessor() = data;
                }
            };
        }

        restore!(images, pyxel::images);
        restore!(tilemaps, pyxel::tilemaps);
        restore!(sounds, pyxel::sounds);
        restore!(musics, pyxel::musics);
        Ok(())
    }

    pub fn to_toml(&self) -> Result<String, String> {
        // A tilemap-only resource resolves its image indices when it is loaded.
        if !self.images.is_empty() {
            for (index, tilemap) in self.tilemaps.iter().enumerate() {
                tilemap.validate_imgsrc(index, self.images.len())?;
            }
        }
        Ok(toml::to_string(self).unwrap())
    }
}

fn validate_grid<T>(
    bank: &str,
    index: usize,
    width: u32,
    height: u32,
    data: &[Vec<T>],
    values_per_cell: u32,
) -> Result<(), String> {
    if width == 0 || height == 0 {
        return Err(format!(
            "Invalid resource data: {bank}[{index}] dimensions must be greater than 0"
        ));
    }
    if width.checked_mul(height).is_none() {
        return Err(format!(
            "Invalid resource data: {bank}[{index}] dimensions are too large"
        ));
    }
    let row_width = width
        .checked_mul(values_per_cell)
        .ok_or_else(|| format!("Invalid resource data: {bank}[{index}] row width is too large"))?
        as usize;

    if data.is_empty() {
        return Err(format!(
            "Invalid resource data: {bank}[{index}].data must not be empty"
        ));
    }
    if data.len() > height as usize {
        return Err(format!(
            "Invalid resource data: {bank}[{index}].data has {} rows, maximum is {height}",
            data.len()
        ));
    }

    for (row_index, row) in data.iter().enumerate() {
        if row.is_empty() {
            return Err(format!(
                "Invalid resource data: {bank}[{index}].data[{row_index}] must not be empty"
            ));
        }
        if row.len() > row_width {
            return Err(format!(
                "Invalid resource data: {bank}[{index}].data[{row_index}] has {} values, maximum is {row_width}",
                row.len()
            ));
        }
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_grid_rejects_empty_row() {
        assert_eq!(
            validate_grid::<u8>("images", 0, 1, 1, &[vec![]], 1),
            Err("Invalid resource data: images[0].data[0] must not be empty".to_string())
        );
    }

    #[test]
    fn test_grid_rejects_dimension_overflow_before_allocation() {
        assert_eq!(
            validate_grid("images", 0, 65536, 65536, &[vec![0_u8]], 1),
            Err("Invalid resource data: images[0] dimensions are too large".to_string())
        );
    }
}
