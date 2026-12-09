# Phase D1 Audio QC Report — "Con Ma Nhà Họ Hứa" (10 Scenes)

## 1. Executive Pass/Fail Summary

| QC Gate | Measured Result | Requirement | Status |
|---|---|---|---|
| **Single-Voice Lock (Zero Gender Switching)** | `10/10` scenes on `vi-VN-NamMinhNeural` (`voices_used = ['vi-VN-NamMinhNeural']`) | 10/10 scenes locked, 0 switches | **PASS** |
| **TTS Engine** | `edge_tts_neural` (`edge_tts_scenes=10`, `fallback_scenes=0`) | Real Neural Edge-TTS | **PASS** |
| **Foley & Ambience Library Size** | **38 stereo 48kHz WAV assets** (`ambience: 8`, `foley: 19`, `cues: 11`) | `>= 35` realistic assets | **PASS** |
| **Contextual SFX Placed** | **25 total events** (**22 distinct assets**) | `>= 18` contextual SFX | **PASS** |
| **Continuous Crossfaded Ambience** | `eerie_house_drone, rain_night_heavy, rain_on_window` (`0.40s` equal-power crossfade) | Continuous rain/house bed | **PASS** |
| **Climax Total Silence Drop** | `1` (`0.55s` total silence before `horror_violin_sting` + `silence_drop_boom`) | `0.55s` silence drop | **PASS** |
| **Integrated Loudness (EBU R128)** | **`-14.0 LUFS`** | Target `-14.0 LUFS` | **PASS** |
| **True Peak Headroom (Zero Clipping)** | **`-1.80 dBTP`** | Strictly `<= -1.0 dBTP` | **PASS** |
| **Output Format & Duration** | `pcm_s16le · 48000Hz · 2ch · 72.40s` | 48kHz Stereo WAV | **PASS** |

---

## 2. Continuous Ambience Bed Timeline (0.40s Equal-Power Crossfades)

Consecutive scenes sharing the same `ambienceBed` are merged into a single phase-continuous loop (zero abrupt scene-cut resets), and transitions between rain exterior, interior rain-on-window, and dark antique mansion room tone crossfade smoothly over `0.40s`:

| Scene | Time Span | Ambience Bed | Scene Title |
|---|---|---|---|
| Scene 1 | `0.00s – 6.83s` | `rain_night_heavy` | Cảnh 1: Biệt Thự Cổ Giữa Đêm Mưa Sài Gòn |
| Scene 2 | `6.83s – 13.63s` | `rain_on_window` | Cảnh 2: Lời Đồn Về Căn Phòng Cuối Hành Lang |
| Scene 3 | `13.63s – 21.00s` | `rain_on_window` | Cảnh 3: Bước Chân Đêm Trên Hành Lang Gỗ |
| Scene 4 | `21.00s – 27.97s` | `eerie_house_drone` | Cảnh 4: Quy Tắc Lạ Lùng Khi Đưa Cơm |
| Scene 5 | `27.97s – 35.30s` | `eerie_house_drone` | Cảnh 5: Tiếng Khóc Văng Vẳng Sau Cánh Cửa |
| Scene 6 | `35.30s – 43.10s` | `eerie_house_drone` | Cảnh 6: Chiếc Mâm Trống Không Đầy Kỳ Lạ |
| Scene 7 | `43.10s – 50.27s` | `rain_on_window` | Cảnh 7: Cơn Tò Mò Lúc Nửa Đêm |
| Scene 8 | `50.27s – 56.50s` | `eerie_house_drone` | Cảnh 8: Áp Sát Mắt Vào Lỗ Khóa |
| Scene 9 | `56.50s – 64.23s` | `eerie_house_drone` | Cảnh 9: Khoảnh Khắc Kinh Hoàng Sau Khe Cửa |
| Scene 10 | `64.23s – 72.40s` | `rain_night_heavy` | Cảnh 10: Sự Thật Đau Lòng Về Cô Con Gái |

---

## 3. Word-Synced Contextual Foley & Cinematic Cue Timeline (25 Events)

Every cue is loaded from `backend/assets/sfx/` (real physically modeled 48kHz stereo WAVs with natural room impulse convolution reverb — ZERO cartoon synth bonks or repetitive sci-fi beeps):

| Scene | SFX Asset | Trigger Word | Time (s) | Volume | Pan | Silence Drop |
|---|---|---|---|---|---|---|
| Scene 1 | `thunder_distant` | `sấm rền` | `5.60s` | `0.68` | `-0.20` | `0.00s` |
| Scene 1 | `water_drip` | `mưa tầm tã` | `4.47s` | `0.45` | `+0.30` | `0.00s` |
| Scene 2 | `clock_tick_slow` | `nhiều năm` | `12.63s` | `0.46` | `+0.25` | `0.00s` |
| Scene 2 | `whisper_eerie` | `truyền tai` | `8.69s` | `0.52` | `-0.35` | `0.00s` |
| Scene 3 | `clock_chime_midnight` | `điểm chuông` | `15.27s` | `0.58` | `+0.30` | `0.00s` |
| Scene 3 | `match_ignite` | `bật que diêm` | `16.77s` | `0.62` | `-0.15` | `0.00s` |
| Scene 3 | `footsteps_wood_slow` | `bước dọc` | `18.93s` | `0.66` | `-0.20` | `0.00s` |
| Scene 4 | `wood_slide_floor` | `đẩy mâm` | `23.55s` | `0.72` | `-0.18` | `0.00s` |
| Scene 4 | `ceramic_bowl_clink` | `chén cơm` | `24.70s` | `0.66` | `+0.16` | `0.00s` |
| Scene 5 | `cloth_rustle` | `quay lưng` | `29.00s` | `0.48` | `+0.15` | `0.00s` |
| Scene 5 | `muffled_sobbing_distant` | `tiếng khóc` | `31.95s` | `0.70` | `-0.35` | `0.00s` |
| Scene 6 | `wood_slide_floor` | `đẩy ra` | `38.90s` | `0.62` | `+0.12` | `0.00s` |
| Scene 6 | `ceramic_bowl_clink` | `chén cơm` | `39.89s` | `0.60` | `-0.15` | `0.00s` |
| Scene 6 | `key_lock_turn` | `ổ khóa` | `41.32s` | `0.56` | `+0.20` | `0.00s` |
| Scene 7 | `thunder_crack` | `mưa bão` | `44.33s` | `0.66` | `+0.00` | `0.00s` |
| Scene 7 | `footsteps_wood_slow` | `bước trở lại` | `46.85s` | `0.58` | `-0.15` | `0.00s` |
| Scene 7 | `door_rattle_locked` | `lay cánh cửa` | `48.12s` | `0.68` | `+0.12` | `0.00s` |
| Scene 8 | `tension_riser_strings` | `im phăng phắc` | `51.21s` | `0.56` | `+0.00` | `0.00s` |
| Scene 8 | `heartbeat_fast` | `lỗ khóa` | `55.06s` | `0.72` | `+0.00` | `0.00s` |
| Scene 9 | `breath_gasp_fear` | `chết lặng` | `57.36s` | `0.62` | `+0.00` | `0.00s` |
| Scene 9 | `horror_violin_sting` | `mắt đỏ` | `61.71s` | `0.76` | `+0.00` | `0.55s` |
| Scene 9 | `silence_drop_boom` | `mắt đỏ` | `61.75s` | `0.80` | `+0.00` | `0.00s` |
| Scene 10 | `piano_dissonant_note` | `hóa ra` | `64.88s` | `0.58` | `+0.00` | `0.00s` |
| Scene 10 | `door_creak_heavy` | `giấu kín` | `69.13s` | `0.50` | `-0.25` | `0.00s` |
| Scene 10 | `reveal_sub_hit` | `cuối cùng` | `71.33s` | `0.56` | `+0.00` | `0.00s` |

---

## 4. Artifact Files
- `artifacts/phaseD1_audio/con_ma_audio_master.wav` (13.26 MB)
- `artifacts/phaseD1_audio/con_ma_manifest.json`
- `artifacts/phaseD1_audio/ffprobe_audio.json`
- `artifacts/phaseD1_audio/AUDIO_QC_REPORT.md`
