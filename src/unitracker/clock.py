"""The C64's clocks and the cycles in a frame at each."""

from vagrant_moses.memmap import NTSC, PAL

PAL_CLOCK_HZ, NTSC_CLOCK_HZ = PAL.clock_hz, NTSC.clock_hz
CYCLES = {video.clock_hz: video.cycles_per_frame for video in (PAL, NTSC)}
