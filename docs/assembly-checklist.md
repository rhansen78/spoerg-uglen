# Assembly checklist

Written before the parts arrived, from the manufacturers' own pages (read 2 January 2027). Nothing here has been done on the bench yet. Where a page did not say, the step says "check" instead of guessing. Correct this file as the build happens.

The order is: one part at a time, and a test after each, so a fault is found where it was made. The enclosure comes last, after everything works on the table.

## Before you start

**Parts added after the first order.** The eye rings need these, and they were missing from the first bill of materials:

- [ ] Soldering iron, solder, and thin wire. The rings have solder pads; Adafruit says clips "do not make reliable connections" to them and recommends soldering wires on.
- [ ] 74AHCT125 level shifter. The Pi's signal is 3.3 V and the rings want 5 V. Adafruit: with a 3.3 V controller "you must use a logic level shifter".
- [ ] A small breadboard or perfboard to hold the level shifter.
- [ ] One resistor, 300 to 500 Ω, for the data line.
- [ ] One capacitor, 500 to 1000 µF, 6.3 V or higher, across the rings' power.
- [ ] Standoffs and screws to hold the X1200 under the Pi. The X1200 packing list names only four M2.5 screws. Check what is in the bag; Geekworm sells a spacer kit separately.

**One open question about the eyes.** Adafruit's page for this ring says it "cannot be used with a Linux-based microcomputer", and the usual Raspberry Pi NeoPixel library's page does not mention the Pi 5 at all. Adafruit also publishes a separate library made for the Pi 5 (`Adafruit-Blinka-Raspberry-Pi5-Neopixel`), which suggests it can be done, but nothing I read confirms this ring on a Pi 5. Stage 5 is where that gets settled. If it fails, the fallback is a small microcontroller that drives the rings and takes commands from the Pi.

**Tools and workspace**

- [ ] Small Phillips screwdriver, tweezers, wire cutters
- [ ] A multimeter, for polarity and for checking 5 V before anything is connected to it
- [ ] A non-metal surface with nothing loose on it
- [ ] A Mac or PC with the microSD reader

**Safety with the cells.** These are unprotected lithium cells. They can deliver a lot of current into a short.

- [ ] Keep them in a case until the moment they go into the holder. Never loose in a pocket or next to tools.
- [ ] No child at the table for stages 2 and 5.
- [ ] Geekworm: keep fingers off the solder pads when inserting cells, use two new cells of the same brand, and never connect cells in series.
- [ ] Do the first charge where you can watch it, on a surface that does not burn.

## Stage 1: the Pi alone

- [ ] Fit the heatsink to the bare Pi 5, following its own instructions.
- [ ] Flash Raspberry Pi OS (64-bit, Lite) to the microSD with Raspberry Pi Imager. Set the hostname, a user, WiFi and SSH in the Imager's settings.
- [ ] Insert the card. Power the Pi from the official 27 W supply, into the Pi's own USB-C socket. This is the only stage where that socket is used.
- [ ] **Test:** it appears on the network and you can log in over SSH.
- [ ] **Test:** `vcgencmd get_throttled` prints `throttled=0x0`.
- [ ] Update it: `sudo apt update && sudo apt full-upgrade`, then reboot. The Pi 5 eye library needs recent firmware and kernel.
- [ ] Shut down (`sudo shutdown now`), wait for the light, unplug.

## Stage 2: the X1200 and the cells

The X1200 sits under the Pi and feeds it through spring pins that press on the Pi's underside. It uses no cable and leaves the 40-pin header free.

- [ ] With everything unpowered, mount the X1200 under the Pi on its standoffs. Tighten all four evenly. Geekworm's known issue: loose standoffs give poor contact and low-voltage warnings.
- [ ] Look from the side: the spring pins touch the Pi, and nothing else does.
- [ ] Check each cell's polarity against the marking in the holder, then insert both. Geekworm: "Make sure to insert the battery before connecting the external charger."
- [ ] Plug the 27 W supply into the **X1200's** USB-C socket. From now on, never into the Pi's. Geekworm: "Do not apply power to your Raspberry Pi 5 via the Type-C USB socket."
- [ ] The Pi should start by itself. If the X1200 does not detect the Pi, it switches off within 3 seconds; that means the spring pins are not making contact.
- [ ] Tell the Pi it has a 5 A supply: run `sudo rpi-eeprom-config -e`, add the lines `PSU_MAX_CURRENT=5000` and `POWER_OFF_ON_HALT=1` at the end, save, reboot.
- [ ] Turn on I2C: `sudo raspi-config`, Interface Options, I2C.
- [ ] **Test:** `sudo apt install i2c-tools` then `i2cdetect -y 1` shows a device at `36` (the battery gauge). If it is missing, Geekworm's advice is to check that pins 3 and 5 under the Pi are clear, and remount.
- [ ] **Test:** `vcgencmd get_throttled` still prints `throttled=0x0`.
- [ ] **Test:** pull the USB-C plug. The Pi keeps running on the cells. Plug it back in.
- [ ] **Test:** `sudo shutdown now`. The X1200 cuts power once the Pi has halted. Press the X1200's button: it starts again.
- [ ] Note for the install script: Geekworm's example scripts differ, and in some the shutdown call is commented out. Reading the battery level does not prove the low-battery shutdown works. That gets its own test later.

The X1200 uses these Pi pins, so nothing else may: GPIO2 and GPIO3 (I2C, pins 3 and 5), GPIO6 (pin 31, power loss), GPIO16 (pin 36, charging control).

## Stage 3: the microphone array

- [ ] Plug the ReSpeaker XVF3800 into one of the Pi's USB ports with its USB-C cable. No speaker yet.
- [ ] **Test:** `arecord -l` lists `reSpeaker XVF3800 4-Mic Array`. Note the card number.
- [ ] **Test:** record five seconds and copy it to the Mac to listen: `arecord -D plughw:CARD,0 -c 2 -r 16000 -f S16_LE -d 5 test.wav`, with the card number in place of `CARD`.
- [ ] Find the microphone openings. Seeed: they are on the side with the Seeed Studio logo, and that side must face the person speaking. Write down which way that is; the enclosure depends on it.
- [ ] Find the mute button and its red light. Decide whether it should be reachable in the finished owl.

## Stage 4: the speaker

The array has its own 5 W amplifier for a 4 Ω speaker on a JST connector. The owl's sound must go out through the array, because that is how it cancels its own voice from the microphones.

- [ ] Check that the speaker's plug fits the array's speaker connector. Neither page I could read gives the connector size, so this is unverified. If it does not fit, do not force it: note both connector types and order an adapter or re-crimp.
- [ ] If your array came in an enclosure, it has to be opened to reach the speaker connector. Seeed routes the speaker cable out through a mounting hole in the bottom cover.
- [ ] Leave the 3.5 mm jack empty. With something plugged in there, the speaker connector is muted.
- [ ] **Test:** `speaker-test -D plughw:CARD,0 -c 2 -t wav` plays a voice. Stop it with Ctrl+C. Volume is the `PCM-1` control in `alsamixer`.
- [ ] **Test:** play sound and record at the same time, then listen to the recording. The played sound should be much quieter in the recording than it was in the room. This is the echo cancellation, and the wake word depends on it.
- [ ] Try the speaker in a few positions relative to the array and repeat the last test. Write down which position cancels best.

## Stage 5: the eyes

Do this stage with the Pi shut down and the supply unplugged until the step that says to power up.

**Solder**

- [ ] Find the four pads on each ring and read their labels: power, ground, data in, data out. Adafruit's product page does not list the names, so go by what is printed on the ring.
- [ ] Solder wires to ring 1: power, ground, data in, data out.
- [ ] Solder wires to ring 2: power, ground, data in. Ring 1's data out goes to ring 2's data in.
- [ ] Solder the capacitor across power and ground, close to the rings. Mind its polarity: the stripe is the negative side.
- [ ] With the multimeter, check there is no short between power and ground.

**Wire** (Adafruit's level-shifter wiring)

| From | To |
|------|----|
| Pi GND (pin 6) | 74AHCT125 ground, its pin 1OE, and the rings' ground |
| Pi 5 V (pin 2 or 4) | 74AHCT125 VCC and the rings' power |
| Pi GPIO18 (pin 12) | 74AHCT125 pin 1A |
| 74AHCT125 pin 1Y | the resistor, then ring 1's data in |

- [ ] Put the resistor at the ring end of the data wire, not the Pi end.
- [ ] Connect ground first, then 5 V, then data. Disconnect in the reverse order.
- [ ] Check every wire against the table once more before powering up.

**Power.** Adafruit's worst case is 60 mA per pixel at full white, which is about 2 A for both rings, on top of the Pi, the array and the speaker. Behind a clear dome the eyes need a fraction of that.

- [ ] Cap the brightness in software at about a fifth from the first test onward, and never show full white.

**Test**

- [ ] Power up. Check `ls -l /dev/pio0` exists. If not, the firmware or kernel is too old; update as in stage 1.
- [ ] Install Adafruit's Pi 5 library in a virtual environment: `pip install Adafruit-Blinka-Raspberry-Pi5-Neopixel`.
- [ ] **Test:** light one pixel dimly. Then all 32. Then a slow colour change.
- [ ] **Test:** with the eyes on, `vcgencmd get_throttled` still prints `throttled=0x0`, and a recording from stage 3 has no new hum or clicks in it.
- [ ] If the rings flicker or show wrong colours, check ground and the level shifter first. If they do not work at all on the Pi 5, stop and fall back to the microcontroller option from the top of this page.

## Stage 6: everything at once

- [ ] Run the Pi, array, speaker and eyes together on the cells alone for 30 minutes, with sound playing now and then.
- [ ] **Test:** no low-voltage warning (`vcgencmd get_throttled`), and the heatsink is warm, not too hot to touch. Read the temperature with `vcgencmd measure_temp`.
- [ ] Note how far the battery gauge fell in those 30 minutes. That gives a first estimate of running time.

## Stage 7: measure for the enclosure

The [first build log entry](build-log/2026-12-31-first-light.md) left the base width, base height and flange width open until now. Measure the working stack before anything is cut.

- [ ] Height of the stack: X1200, cells, Pi, heatsink, and the wires standing up from the header
- [ ] Footprint of the stack including the plugs sticking out: the USB-C supply on the X1200 and the USB cable to the array
- [ ] The array: width, depth, height, and where its microphone openings and USB socket are
- [ ] Where the speaker cancelled best in stage 4, and the distance from it to the array
- [ ] The dome: flange width, hole spacing and hole size, measured on the part itself
- [ ] Where the X1200's button ends up, and how it will be pressed from outside
- [ ] How the cells come out for replacement without taking the owl apart
- [ ] Air: a fanless Pi needs openings low and high in the base

Then the base can be drawn and the DXF made.

## Sources

- Geekworm X1200: <https://wiki.geekworm.com/X1200>, <https://wiki.geekworm.com/X1200_Hardware>, <https://wiki.geekworm.com/X120X_Software>
- Seeed ReSpeaker XVF3800: <https://wiki.seeedstudio.com/respeaker_xvf3800_introduction/>
- Adafruit NeoPixel wiring and best practices: <https://learn.adafruit.com/neopixels-on-raspberry-pi/raspberry-pi-wiring>, <https://learn.adafruit.com/adafruit-neopixel-uberguide/best-practices>, <https://learn.adafruit.com/adafruit-neopixel-uberguide/powering-neopixels>
- Adafruit NeoPixel Ring 16: <https://www.adafruit.com/product/1463>
- Adafruit's Pi 5 NeoPixel library: <https://github.com/adafruit/Adafruit_Blinka_Raspberry_Pi5_Neopixel>

Not found: the Seeed page for the speaker returned "not found", so its connector is unverified.
