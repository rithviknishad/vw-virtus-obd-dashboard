<div align="center">

# Virtus Live

**See what your Volkswagen Virtus is doing under the bonnet, live, from a small Bluetooth adapter and your computer.**

<img src=".github/assets/live.gif" alt="Virtus Live: the engine speed climbs from idle to over 3,000 rpm as the car pulls away, and the status line changes from Idling to Moving at 28 km/h" width="100%">

</div>

## What you get

### Your engine, at a glance

A big live engine-speed readout, with one plain sentence underneath that says what the car is doing: *"Idling with coolant at 91 °C, 14.1 V on the electrical system and 62% fuel in the tank."* A status badge at the top shows how well the adapter is keeping up.

<img src=".github/assets/hero.png" alt="The top of the dashboard: a large rpm figure, a one-line summary of the car's state, and a live engine-speed chart in a window frame" width="100%">

### A health check you can read

See whether the car has stored any trouble codes and whether the check-engine light is on. The car's own self-tests (misfire, fuel system, catalyst, oxygen sensors and more) show as **ready** or **incomplete**, so you can see at a glance which checks the car has finished.

Right below sit the numbers you'd look for first: speed, coolant temperature, electrical-system voltage and fuel level. Twelve more follow, including boost, fuel-rail pressure, lambda and catalyst temperature.

<img src=".github/assets/health.png" alt="The diagnostics panel with no stored trouble codes and all readiness monitors ready, followed by large figures for speed, coolant, voltage and fuel, and a grid of twelve more readings" width="100%">

### Trends, not just numbers

Follow vehicle speed, coolant temperature, fuel trims, and engine load against throttle over the last 1, 5 or 15 minutes. Hover over any chart to read exact values, or switch it to a table.

<img src=".github/assets/explore.gif" alt="Hovering over the speed chart shows exact values; switching between 1, 5 and 15 minutes rescales every chart; the speed chart flips to a table and back" width="100%">

### How you drive

How much time the engine spends idling, at heavy load or at high rpm, plus how many hard accelerations you make, how far you've gone and your average moving speed. Your car doesn't report fuel flow, so this shows driving habits rather than km/l. Those habits decide how far a tank goes.

<img src=".github/assets/efficiency.png" alt="The driving-efficiency section: bars for idling, heavy load and high rpm as shares of engine-running time, and tiles for distance, engine-running time, hard accelerations and average moving speed" width="100%">

### Every signal, decoded

Every reading the engine computer sends, alongside the raw bytes it arrived as. The Vehicle card shows the car's identity, with the VIN hidden until you click **Show**.

<img src=".github/assets/signals.png" alt="A table of decoded readings with their raw bytes, next to a Vehicle card with a partly hidden VIN" width="100%">

### Fits any screen

The layout adapts from a wide monitor down to a phone-sized window.

<p align="center"><img src=".github/assets/phone.png" alt="The dashboard in a narrow, phone-sized window" width="320"></p>

## Built to be safe

- **Read-only.** It asks the car only for live data, stored codes and vehicle information, and won't send anything else.
- **Stays on your computer.** The dashboard runs on your own machine, and readings from your car aren't sent anywhere.
- **Easy on the battery.** Once the car stops answering, it checks only once every 5 seconds, so it won't keep the car's electronics awake.
- **Honest about gaps.** Affordable adapters miss some replies. Values that haven't updated recently fade, and charts leave a gap rather than guessing.

## What you need

- **A Volkswagen Virtus.** Other petrol cars that use standard OBD-II over CAN will probably work too, though some readings may be missing.
- **A Bluetooth Low Energy OBD-II adapter** that's ELM327-compatible. It plugs into the diagnostic port under the dashboard, usually near the driver's knees.
- **A computer with Bluetooth** and Python 3.10 or newer. Virtus Live was made on a Mac; Windows and Linux should work but haven't been tested.

## Getting started

1. Plug the adapter into the car and switch the ignition on.
2. Download this project, then install the one thing it needs:

   ```bash
   pip install -r requirements.txt
   ```

3. Connect to the adapter. Run this from a terminal app that's allowed to use Bluetooth (on a Mac, you'll be asked the first time):

   ```bash
   python obd_bridge.py
   ```

   It looks for an adapter named **OBDBLE**. If yours has a different name, run `python scan.py` to find it, then pass that name: `python obd_bridge.py "Your adapter"`.

4. In a second terminal window, start the dashboard, then open **http://127.0.0.1:8765** in your browser:

   ```bash
   python dashboard_server.py
   ```

## Good to know

**Why do some numbers fade, or some lines have gaps?**
Budget adapters lose some replies. A value that hasn't updated for 10 seconds fades, and charts leave a gap instead of joining the dots.

**Can it show fuel economy in km/l?**
Not directly, because the car doesn't report fuel flow. The driving-efficiency section shows the habits that affect it.

**Can I use it while driving?**
Let a passenger watch it. Keep your own eyes on the road.

**Should I leave it running?**
Stop it when you leave the car. Most adapters draw a little power from the car even when it's switched off, so unplug the adapter if you won't be driving for a while.

---

<sub>Screenshots and clips show demo data. Volkswagen and Virtus are trademarks of Volkswagen AG. This project is not affiliated with or endorsed by Volkswagen.</sub>
