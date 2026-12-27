# Third-party notices

Tonable is an independent project and is not affiliated with Ableton AG.
Ableton and Live are trademarks of Ableton AG.

The projects below informed Tonable's implementation. Their MIT license notices
are retained here. Source comments identify the relevant techniques, including
command timeout cancellation and automation event ordering. These notices do not
cover Ableton software, presets or packs; none are bundled with Tonable.

## Attribution policy

When incorporating third-party code, identify its source in the affected file
and retain its copyright and license notice here. Keep upstream branding out of
Tonable's product name and artwork.

## Groove MIDI Dataset

https://magenta.tensorflow.org/datasets/groove

Copyright Google LLC, licensed under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/). `src/tonable/feel.json` contains medians
that Tonable computed from the recordings; the recordings are not included.
Jon Gillick, Adam Roberts, Jesse Engel, Douglas Eck and David Bamman, "Learning to
Groove with Inverse Sequence Transformations", ICML 2019.

## Lakh MIDI Dataset

https://colinraffel.com/projects/lmd/

Licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).
`src/tonable/songs.json` contains percentiles and shares that Tonable computed from the
files; the files are not included. Colin Raffel, "Learning-Based Methods for Comparing
Sequences, with Applications to Audio-to-MIDI Alignment and Matching", PhD thesis, 2016.
Songs were matched to genres through the Million Song Dataset (Thierry Bertin-Mahieux,
Daniel P. W. Ellis, Brian Whitman and Paul Lamere, ISMIR 2011) and the MSD Allmusic
genre assignments of TU Wien (Alexander Schindler, Rudolf Mayer and Andreas Rauber,
ISMIR 2012); neither is included.

## Sound models: not included

The optional extra `models` installs Demucs (MIT, Meta Platforms and Alexandre Défossez)
and onnxruntime (MIT, Microsoft). `tonable models` downloads an ONNX copy of LAION's CLAP
model (Apache 2.0), and Demucs downloads its own weights, for which its author names no
license. None of them is part of Tonable's archives.

## Chordonomicon: not MIT, non-commercial

https://arxiv.org/abs/2410.22046

Licensed under CC BY-NC 4.0 (https://creativecommons.org/licenses/by-nc/4.0/).
`src/tonable/noncommercial/chords.json` contains numbers that Tonable computed from the
dataset and keeps this license. The dataset is not included. See
`src/tonable/noncommercial/LICENSE.md` for the authors and for use without this file.

## ableton-live-mcp

https://github.com/wstierhout/ableton-live-mcp

```
MIT License

Copyright (c) 2025 Siddharth Ahuja
Copyright (c) 2026 wstierhout

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Producer Pal

https://github.com/adamjmurray/producer-pal

Producer Pal is a trademark. Tonable uses its own product name and artwork.

```
MIT License

Copyright (c) 2025-2026 Adam Murray and Producer Pal contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```
