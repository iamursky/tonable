# How to make a full track

Work in this order. Finish one step before you start the next.

1. Brief. Start from the user's taste, shown before this guide. Fix genre, tempo, key,
   length, mood and one reference track. If the user did not say, choose, and
   tell the user what you chose. Read the genres topic, then songs with the nearest genre.
2. Main section first. Write the fullest 8 bars (drop or chorus) in one scene. Other
   sections come from it by removing and changing parts.
3. Drums and bass together. They must work alone before you add chords.
4. Harmony, then one main idea (a hook). One lead part at a time is enough.
5. Sounds. Read the sound topic. Use choose_sound,
   find_in_library and load_device. Choose sounds that fit the register of
   each part. Change parts and sounds before you reach for EQ.
6. Variation. Copy the idea and change one thing: rhythm, notes, harmony, sound or
   form. Make the next version from the last one, not from the original.
7. Sections. Build intro, build, break and outro as scenes from the main one. Write
   movement with write_envelope while clips are still in Session: Tonable cannot write
   envelopes to timeline clips.
8. Arrangement. Place scenes with arrangement place_scene, add locators, then remove
   parts where the track feels full for too long.
9. Balance: volume, pan, sends, sidechain. Read the mix topic.
10. Check. Run review_music, fix what matters, run it again. Use listen to measure the
    sound: Live plays out loud, so tell the user first. Then ask the user to
    listen. Numbers do not show if it is good: ask about 2-3 exact places, for example "is
    the bass too loud in bars 33-48?" Save the answer with taste, in the user's words,
    and for a complaint the fitting number from study (measure, value, at). Before that,
    ask for Cmd+S and call taste action=draft: it writes down the sounds of this draft.

Rules that prevent weak results:
- Do not stop at a loop when the user asked for a track.
- Correct notes are not the goal. A part can be in key and still be the wrong style:
  compare rhythm, density, register and sound with the genre.
- Each part needs a job: pulse, low end, harmony, hook, texture or transition. Remove
  a part without a job.
- Break any rule here when the user or the genre asks for it.

Sources: makingmusic.ableton.com (Dennis DeSantis: Creating Variation 2, Arranging as a
Subtractive Process); arxiv.org/abs/2606.22708 (write, measure, revise);
aclanthology.org/2026.findings-emnlp.626 (in key does not mean in style).
