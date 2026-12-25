# Starter Hardware Runbook (`<ROBOT_NAME>`)

> Replace `<PLACEHOLDER>` values with your robot's verified datasheet limits before any power-on.

## Circuit State Definitions

- **`DEAD`:** bench supply **OFF & unclipped**, battery **OUT**, **ALL** USB cables **OUT**, meter reads **`~0 V` DC**.
- **`POWER UP`:** supply unclipped, set voltage & current limit → meter polarity → supply **OFF**, clip → USB in (only if step says so) → supply **ON**.

## Stage 1 — Desk & First Safe Power-On

1. **Desk weigh-in (`S1-T0-R1`):** weigh unpowered robot (`DEAD`, battery out) on a `±1 g` scale.
2. **Dead short-circuit sweep (`S1-T0-R3`):** while `DEAD`, prove meter (`0 Ω` touched, `OL` apart), then measure power rail to `GND` resistance (`> 1 kΩ` or `OL`).
3. **Bare-supply polarity check (`S1-T0-R2`):** with alligator leads **unclipped**, dial current-limited bench supply to target voltage & current limit, measure bare-lead DC volts and polarity (`+` red, `−` black), then turn supply **OFF**.
4. **Gate `stage1_power`:** run `python3 hardware/check_build_book.py --ready-for stage1_power` (requires weight + dead short check + bare-supply polarity!). Only on exit `0`: with supply **OFF**, clip the supply, clip the meter to the logic rail, then power **ON**.
5. **Read main logic rail (`S1-T1-R1`):** do not touch the clips while `LIVE`; read DC volts hands-free, then `GO DEAD`.
6. **Gate `stage1_next`:** run `python3 hardware/check_build_book.py --ready-for stage1_next` before moving to the next stage.
