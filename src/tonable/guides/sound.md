# Sounds and synth settings

First look for a preset: find_in_library with the role and kind=sound or instrument, for
example "sub bass", "pluck", "warm pad". Load it, read_device, then change a few
parameters. Build from zero only when no preset fits. Preset names differ between
installations: use only names that the search returned. `tonable import-nks` adds Native Instruments
synth presets.

Which synth:
- Drift: simple analog sounds. Bass, warm pads, leads. The fastest to set.
- Wavetable: moving or bright sounds. Wide pads, modern bass, plucks.
- Operator: FM and pure sine. Sub, bells, electric piano, kicks.

Starting settings (change them by ear):

| Role | Settings |
|---|---|
| Sub or 808 | Operator, sine, 1 voice. Short pitch envelope for the attack, glide about 100 ms for slides |
| Analog bass | Drift, Mono. Low-pass type II at 455 Hz, resonance 0.27. Envelope 2: attack 0, decay 350 ms, sustain 0, to filter +27 % |
| Reese | Wavetable, saw, Mono, unison Classic, release 600 ms. High-pass it near 150 Hz and put a clean sub under it |
| Wobble | Wavetable, Mono, rich table, low-pass, synced LFO on filter frequency |
| Pad | Drift, two saws, the second one octave up, Unison strength 34 %, Drift 51 %. Low-pass 200 Hz opened by Envelope 2 (attack 4 s, 36 %). Attack 1.6 s, long release |
| Pluck | Any synth: attack 0, decay 150-400 ms, sustain 0, and the same short envelope on the filter |
| Lead | Drift, Mono or Unison with little strength, short glide, sustain 100 %, filter open |
| Acid | Drift, Mono, one saw, short glide. Low-pass low, resonance high, short envelope to filter |
| Bell | Operator, B into A, both sine, B coarse 2. Raise B slowly; decay long on A |
| Electric piano | Same as the bell, B with a short decay, velocity on B level |
| Kick | Operator, sine an octave down, sustain 0. Pitch envelope +48 falling in 180 ms, body decay 135 ms |

Values for pluck, lead and acid are chosen for Tonable. The others come from the sources.

Rules:
- One part, one job, one register. If two sounds are both wide and bright, make one
  narrow or dark.
- Bass and sub: Mono, no unison, no reverb. Width belongs to pads and leads.
- Fast parts need a short release, or the notes run together.
- Low-pass frequency sets how near a sound feels. Lower it before you add EQ.
- Movement: a slow LFO (0.1-0.3 Hz) or a second envelope on wavetable position or filter.
  Small amounts. Over a section, write filter frequency with write_envelope.
- Long attack sounds late: start the notes a little earlier or shorten the attack.
- Unison and long releases cost CPU. In Drift, Unison uses four voices per note.
- Velocity must do something: map it to filter or FM level, not only volume.

With Tonable:
- read_device first: use the exact parameter names and units it returns.
- Voice mode, unison mode, wavetables and modulation routes are not parameters. Set them
  with configure_device; call it with only the target to see the options.
- For Wavetable set the category first, then the wavetable.
- After each sound: listen to the part alone and with the bass, then ask the user.

Sources: Ableton Live 12 manual, Live Instrument Reference; edmprod.com, Wavetable and
Operator guides; bonedo.de, Sounddesign mit Ableton Drift; aulart.com, kick drum with
Operator; violetrecording.com, How to Use Operator.
