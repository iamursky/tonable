# Drums and groove

Times are beats from the bar start, as in write_clip: 0 is beat 1, 1 is beat 2, and
0.25 is one 16th note. Live's default Drum Rack: C1 kick, D1 snare, F#1 closed hat,
A#1 open hat. Kits differ: read the pads with read_track first.

Basic patterns (one 4/4 bar):

| Pattern | Kick | Snare or clap | Hats |
|---|---|---|---|
| Rock | 0, 2 | 1, 3 | every 0.5 |
| House | 0, 1, 2, 3 | 1, 3 | open at 0.5, 1.5, 2.5, 3.5 |
| 3-step (afro house) | 0, 2, 3; quiet 2.5 every second bar | none | shaker every 0.25 |
| Hip-hop | 0, 2.5 | 1, 3 | every 0.5, swung |
| 2-step garage | 0, 2.5 | 1, 3 | off the beat, swung 16ths |
| Drum and bass 2-step | 0, 2.5 | 1, 3 | every 0.5 plus light 16ths |
| Trap (half-time) | 0, 3.5, then 0.5 in bar 2 | 2 | every 0.5 with short 32nd rolls |
| Dembow | 0, 1, 2, 3 | 0.75, 1.5, 2.75, 3.5 | every 0.5 |

Make it groove:
- Syncopation: a medium amount works best. In a study of 50 drum breaks, people wanted
  to move most at a medium level, less at low and high levels. Keep the backbeat
  steady and move some kicks off the beat.
- Swing: X % puts every second 16th at X / 100 * 0.5 beats inside its 8th note. 50 %
  is straight (0.25), 55 % is 0.275, 60 % is 0.30. House often uses 55-60 %.
- Groove pool: Tonable cannot add grooves. If the pool is empty, write swing into the
  note starts.
- Milliseconds to beats: ms * BPM / 60000.

How drummers play (medians, 396 recordings, 10 drummers):
- The loudest hits of a drum are on the beat. As a share of that: hats 0.78 on the
  off-beat 8th and about 0.6 on the 16ths between; snare ghost notes about 0.5, in soul
  0.25; kick 0.7-0.75 on those 16ths.
- 8ths are straight, but in jazz the off-beat 8th sits near 0.63.
- Snare hits on the second and fourth 16th come 5-6 ms late, in soul 18-24 ms.
- Two drums on one beat are about 10 ms apart from hit to hit.
- Kick after beat 1: rock at 2, then 2.5; funk at 2.5, then 0.5 and 0.75; soul at 2.5.

Write played styles on the grid, then run edit_notes action=humanize with the nearest
style: it adds this timing and velocity. Keep techno, house and trap on the grid; there
is no data for them.

Velocity (starting values chosen for Tonable, not from a source): kick 110-120, backbeat
100-115. velocity_deviation 5-12 on hats and shakers adds small changes on each pass.

Keep it alive:
- Change something small every 4 bars and something clear every 8.
- Fills last one bar or less. Played ones: mostly snare and toms, 4-5 hits per beat, and
  the second half is louder. Often removing the last two kicks is enough.
- When hands play a fill, the hats usually stop.
- Closed and open hat should not ring together: use a choke group.

Sources: Groove MIDI Dataset (Google LLC, CC BY 4.0), measured by Tonable; Open Music
Theory, Drumbeats and Swing Rhythms (CC BY-SA 4.0); sekta.live, afro house; Witek et al.
2014, PMC3989225 (CC BY); attackmagazine.com Beat Dissected;
native-instruments.com drum patterns; musicradar.com UK garage and drum and bass.
