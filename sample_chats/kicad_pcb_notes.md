---
title: KiCad 4-Layer ESP32-S3 PCB Review Notes
updated_at: 2026-09-20T18:10:00Z
---

# KiCad 4-Layer ESP32-S3 PCB Review Notes

**User:** Reviewing our KiCad 8 schematic for the ESP32-S3 sensor node before generating Gerbers. Anything missing on the USB-C port or power rail?

**Assistant:** Check these three items before running DRC:
1. **USB-C CC1/CC2 Pull-Downs:** Ensure both `CC1` and `CC2` have dedicated 5.1k ohm resistors to GND so USB-C hosts supply 5V VBUS reliably.
2. **3.3V Buck Regulator Decoupling:** Place the 10uF and 100nF ceramic capacitors within 2mm of the ESP32-S3 `VDD3P3` pins, with vias directly to the inner layer 2 solid GND plane.
3. **4-Layer Stackup & Keepout:** Use Signal / GND / 3V3 / Signal stackup, and keep copper planes pulled back at least 15mm under the PCB trace antenna.

**User:** Updated the KiCad netlist, added the 5.1k resistors on CC1/CC2, and DRC passed with 0 errors.
