"""
hmi.py
------
A Pygame-based visual HMI (Human-Machine Interface) dashboard for the
PLC conveyor sorting system. This is the "digital twin" demo layer -- it
imports plc_core as a black box and only visualizes its inputs/outputs.
No control logic lives here; see plc_core/ for that.

Controls
--------
  Click START / STOP     : hold down to simulate holding the physical button
                            (500ms debounce window is visible in real time)
  Click E-STOP            : trips the hardware safety relay immediately
  Click RESET FAULT       : requests a fault-clear (only works once E-STOP
                            has also been released via "Release E-Stop")
  Click RELEASE E-STOP    : simulates the physical twist-release + manual
                            reset at the station
  B key                   : spawn a normal (short) box
  H key                   : spawn a tall box (will trigger the reject pusher)
  A key                   : toggle auto box-spawning
  ESC / close window      : quit

Run with:  python -m dashboard.hmi   (from the project root)
"""

import random
import sys

import pygame

from plc_core.fsm import State
from plc_core.plc import ConveyorPLC, PLCInputs, TRANSIT_DELAY_SECONDS
from plc_core.safety import HardwareSafetyRelay

# ---- Layout constants -------------------------------------------------
WIDTH, HEIGHT = 1100, 620
BELT_Y = 300
BELT_HEIGHT = 60
PIXELS_PER_METER = 200
BELT_SPEED_PPS = 0.5 * PIXELS_PER_METER  # matches BELT_SPEED_MPS in plc_core

PROX_SENSOR_X = 260
TALL_SENSOR_X = 300
PUSHER_X = TALL_SENSOR_X + int(0.75 * PIXELS_PER_METER)  # matches TRANSIT_DISTANCE_M
SENSOR_ZONE_HALF_WIDTH = 6

BOX_NORMAL_W, BOX_NORMAL_H = 50, 40
BOX_TALL_W, BOX_TALL_H = 50, 70

# ---- Colors -------------------------------------------------------------
BG = (18, 22, 28)
BELT_COLOR = (60, 65, 75)
BELT_EDGE = (90, 96, 108)
BOX_NORMAL_COLOR = (210, 160, 90)
BOX_TALL_COLOR = (200, 90, 90)
SENSOR_COLOR_OFF = (70, 130, 180)
SENSOR_COLOR_ON = (80, 220, 255)
TEXT_COLOR = (230, 230, 235)
PANEL_BG = (28, 32, 40)
STATE_COLORS = {
    State.IDLE: (140, 140, 150),
    State.RUNNING: (80, 200, 120),
    State.SORTING: (230, 190, 60),
    State.FAULT: (220, 70, 70),
}
BEACON_ON = (255, 60, 60)
BEACON_OFF = (80, 30, 30)
BUTTON_BG = (45, 50, 60)
BUTTON_BG_HOVER = (60, 66, 78)
BUTTON_TEXT = (235, 235, 240)


class Box:
    def __init__(self, x: float, tall: bool):
        self.x = x
        self.tall = tall
        self.w = BOX_TALL_W if tall else BOX_NORMAL_W
        self.h = BOX_TALL_H if tall else BOX_NORMAL_H

    def rect(self) -> pygame.Rect:
        y = BELT_Y - self.h
        return pygame.Rect(int(self.x), int(y), self.w, self.h)

    def overlaps_x(self, sensor_x: float) -> bool:
        return self.x <= sensor_x <= self.x + self.w


class Button:
    def __init__(self, rect, label, color=BUTTON_BG):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.color = color

    def draw(self, surface, font, hovered: bool):
        color = BUTTON_BG_HOVER if hovered else self.color
        pygame.draw.rect(surface, color, self.rect, border_radius=6)
        pygame.draw.rect(surface, (100, 105, 115), self.rect, width=2, border_radius=6)
        text = font.render(self.label, True, BUTTON_TEXT)
        surface.blit(
            text,
            (
                self.rect.centerx - text.get_width() // 2,
                self.rect.centery - text.get_height() // 2,
            ),
        )

    def is_hovered(self, pos) -> bool:
        return self.rect.collidepoint(pos)


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("PLC Conveyor Sorting System — HMI Dashboard")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("consolas", 18)
    font_small = pygame.font.SysFont("consolas", 15)
    font_big = pygame.font.SysFont("consolas", 24, bold=True)

    relay = HardwareSafetyRelay()
    plc = ConveyorPLC(safety_relay=relay)

    boxes = []
    auto_spawn = True
    spawn_timer = 0.0
    spawn_interval = 2.2

    btn_start = Button((40, 500, 130, 45), "START")
    btn_stop = Button((190, 500, 130, 45), "STOP")
    btn_estop = Button((360, 500, 160, 45), "E-STOP", color=(120, 40, 40))
    btn_release = Button((540, 500, 190, 45), "RELEASE E-STOP")
    btn_reset = Button((750, 500, 170, 45), "RESET FAULT")

    running = True
    while running:
        dt = clock.tick(60) / 1000.0
        mouse_pos = pygame.mouse.get_pos()
        mouse_down = pygame.mouse.get_pressed()[0]

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_b:
                    boxes.append(Box(x=-BOX_NORMAL_W, tall=False))
                elif event.key == pygame.K_h:
                    boxes.append(Box(x=-BOX_TALL_W, tall=True))
                elif event.key == pygame.K_a:
                    auto_spawn = not auto_spawn
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if btn_estop.is_hovered(mouse_pos):
                    relay.press("estop_1")
                elif btn_release.is_hovered(mouse_pos):
                    relay.manual_reset("estop_1")

        # Auto spawn boxes for a hands-off demo
        if auto_spawn:
            spawn_timer += dt
            if spawn_timer >= spawn_interval:
                spawn_timer = 0.0
                boxes.append(Box(x=-BOX_NORMAL_W, tall=random.random() < 0.4))

        # Build PLC inputs for this frame
        raw_start = mouse_down and btn_start.is_hovered(mouse_pos)
        raw_stop = mouse_down and btn_stop.is_hovered(mouse_pos)
        fault_reset_requested = mouse_down and btn_reset.is_hovered(mouse_pos)

        raw_prox = any(b.overlaps_x(PROX_SENSOR_X) for b in boxes)
        raw_tall = any(
            b.tall and b.overlaps_x(TALL_SENSOR_X) for b in boxes
        )

        inputs = PLCInputs(
            raw_start_pb=raw_start,
            raw_stop_pb=raw_stop,
            raw_prox_sensor=raw_prox,
            raw_tall_sensor=raw_tall,
            fault_reset_requested=fault_reset_requested,
        )
        outputs = plc.scan_cycle(inputs, dt_seconds=dt)

        # Move boxes only if the motor is actually energized
        if outputs.q_conv_motor:
            for b in boxes:
                b.x += BELT_SPEED_PPS * dt

        # Pusher fires -> remove the tall box nearest the pusher position
        if outputs.q_reject_push:
            candidates = [
                b for b in boxes if b.tall and abs((b.x + b.w / 2) - PUSHER_X) < 40
            ]
            if candidates:
                boxes.remove(min(candidates, key=lambda b: abs((b.x + b.w / 2) - PUSHER_X)))

        # Remove boxes that ran off the right edge (sorted / passed through)
        boxes = [b for b in boxes if b.x < WIDTH + 60]

        # ---- Drawing ---------------------------------------------------
        screen.fill(BG)

        # Belt
        pygame.draw.rect(screen, BELT_COLOR, (0, BELT_Y, WIDTH, BELT_HEIGHT))
        pygame.draw.line(screen, BELT_EDGE, (0, BELT_Y), (WIDTH, BELT_Y), 2)
        pygame.draw.line(
            screen, BELT_EDGE, (0, BELT_Y + BELT_HEIGHT), (WIDTH, BELT_Y + BELT_HEIGHT), 2
        )

        # Sensors
        prox_color = SENSOR_COLOR_ON if raw_prox else SENSOR_COLOR_OFF
        pygame.draw.line(screen, prox_color, (PROX_SENSOR_X, BELT_Y - 90), (PROX_SENSOR_X, BELT_Y), 3)
        screen.blit(font_small.render("PROX", True, prox_color), (PROX_SENSOR_X - 18, BELT_Y - 110))

        tall_color = SENSOR_COLOR_ON if raw_tall else SENSOR_COLOR_OFF
        pygame.draw.line(screen, tall_color, (TALL_SENSOR_X, BELT_Y - 90), (TALL_SENSOR_X, BELT_Y), 3)
        screen.blit(font_small.render("HEIGHT", True, tall_color), (TALL_SENSOR_X - 10, BELT_Y - 130))

        # Pusher
        pusher_active = outputs.q_reject_push
        pusher_color = (255, 120, 60) if pusher_active else (110, 110, 120)
        pygame.draw.rect(screen, pusher_color, (PUSHER_X - 6, BELT_Y - 10, 12, BELT_HEIGHT + 20))
        screen.blit(font_small.render("PUSHER", True, pusher_color), (PUSHER_X - 25, BELT_Y + BELT_HEIGHT + 6))

        # Boxes
        for b in boxes:
            color = BOX_TALL_COLOR if b.tall else BOX_NORMAL_COLOR
            pygame.draw.rect(screen, color, b.rect(), border_radius=4)
            pygame.draw.rect(screen, (0, 0, 0), b.rect(), width=1, border_radius=4)

        # Warning beacon
        beacon_center = (WIDTH - 60, 60)
        beacon_color = BEACON_ON if outputs.q_warn_light else BEACON_OFF
        pygame.draw.circle(screen, beacon_color, beacon_center, 24)
        pygame.draw.circle(screen, (0, 0, 0), beacon_center, 24, width=2)

        # State panel
        panel_rect = pygame.Rect(20, 20, 420, 220)
        pygame.draw.rect(screen, PANEL_BG, panel_rect, border_radius=8)
        pygame.draw.rect(screen, (60, 65, 75), panel_rect, width=1, border_radius=8)

        state_color = STATE_COLORS[outputs.state]
        screen.blit(font_big.render(f"STATE: {outputs.state.name}", True, state_color), (36, 36))
        screen.blit(
            font.render(f"Motor: {'ON' if outputs.q_conv_motor else 'off'}", True, TEXT_COLOR),
            (36, 76),
        )
        screen.blit(
            font.render(
                f"Batch: {outputs.batch_count} / {outputs.batch_size}", True, TEXT_COLOR
            ),
            (36, 100),
        )
        screen.blit(
            font.render(
                f"Transit timer: {outputs.transit_timer_elapsed:0.2f}s / "
                f"{outputs.transit_timer_preset:0.2f}s",
                True,
                TEXT_COLOR,
            ),
            (36, 124),
        )
        estop_txt = (
            ", ".join(sorted(outputs.estop_tripped_stations))
            if outputs.estop_tripped_stations
            else "none"
        )
        screen.blit(
            font.render(f"E-Stop tripped: {estop_txt}", True, TEXT_COLOR), (36, 148)
        )
        if outputs.fault_reason:
            screen.blit(
                font_small.render(f"Fault: {outputs.fault_reason}", True, (255, 130, 130)),
                (36, 172),
            )
        screen.blit(
            font_small.render(
                f"Auto-spawn: {'ON' if auto_spawn else 'off'}  (A to toggle, "
                f"B=box, H=tall box)",
                True,
                (150, 155, 165),
            ),
            (36, 200),
        )

        # Buttons
        for btn in (btn_start, btn_stop, btn_estop, btn_release, btn_reset):
            btn.draw(screen, font, btn.is_hovered(mouse_pos))

        pygame.display.flip()

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
