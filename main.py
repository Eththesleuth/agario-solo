import math
import random
import sys
import time

import sys
IS_WEB = sys.platform == "emscripten"


import pygame

# ----------------------------
# Config
# ----------------------------
SCREEN_W, SCREEN_H = 1280, 720  # Desktop dev size; iPad Safari will scale canvas
TARGET_FPS = 60
WORLD_W, WORLD_H = 4200, 4200
PELLET_COUNT = 350
BOT_COUNT = 16
SAFE_EAT_RATIO = 1.10  # must be this many times larger to eat
JOYSTICK_RADIUS = 72
JOYSTICK_INNER = 34
MOBILE_JOYSTICK_MARGIN = 24

BG_COLOR = (245, 247, 250)
GRID_COLOR = (230, 235, 242)
TEXT_COLOR = (40, 45, 60)
UI_ACCENT = (64, 120, 255)

random.seed(3)

# ----------------------------
# Helpers
# ----------------------------
def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v

def lerp(a, b, t):
    return a + (b - a) * t

def dist2(ax, ay, bx, by):
    dx = ax - bx
    dy = ay - by
    return dx * dx + dy * dy

def circle_overlap(ax, ay, ar, bx, by, br):
    r = ar + br
    return dist2(ax, ay, bx, by) <= r * r

def mass_to_radius(m):
    # Area ~ mass; area = pi * r^2 => r ~ sqrt(m/pi)
    return max(8, math.sqrt(m / math.pi) * 12.0)

def radius_to_mass(r):
    return (r / 12.0) ** 2 * math.pi

def within_view(x, y, r, camx, camy, sw, sh, margin=100):
    sx = x - camx
    sy = y - camy
    return -margin - r <= sx <= sw + margin + r and -margin - r <= sy <= sh + margin + r

# ----------------------------
# Entities
# ----------------------------
class Entity:
    __slots__ = ("x", "y", "r", "mass", "color", "vx", "vy")

    def __init__(self, x, y, r, color):
        self.x = x
        self.y = y
        self.r = r
        self.mass = radius_to_mass(r)
        self.color = color
        self.vx = 0.0
        self.vy = 0.0

    def draw(self, surf, camx, camy):
        if within_view(self.x, self.y, self.r, camx, camy, surf.get_width(), surf.get_height()):
            pygame.draw.circle(surf, self.color, (int(self.x - camx), int(self.y - camy)), int(self.r))

class Pellet(Entity):
    __slots__ = ("x", "y", "r", "mass", "color", "vx", "vy")
    def __init__(self, x, y):
        r = random.randint(3, 5)
        color = random.choice([(90, 200, 250), (100, 220, 160), (255, 180, 90), (245, 120, 150), (180, 160, 255)])
        super().__init__(x, y, r, color)

class Bot(Entity):
    __slots__ = ("x", "y", "r", "mass", "color", "vx", "vy", "heading", "speed", "change_t", "target")
    def __init__(self, x, y, r=None):
        r = r if r else random.randint(14, 26)
        color = (
            random.randint(60, 220),
            random.randint(60, 220),
            random.randint(60, 220),
        )
        super().__init__(x, y, r, color)
        self.heading = random.uniform(0, math.tau)
        self.speed = 70.0  # px/s base
        self.change_t = 0.0
        self.target = None

    def think(self, player, dt):
        # Flee from bigger, chase smaller, wander
        vecx = player.x - self.x
        vecy = player.y - self.y
        d2 = vecx * vecx + vecy * vecy
        if d2 > 1:
            d = math.sqrt(d2)
            dirx, diry = vecx / d, vecy / d
        else:
            dirx, diry = 0.0, 0.0

        me_bigger = self.mass > player.mass * SAFE_EAT_RATIO
        player_bigger = player.mass > self.mass * SAFE_EAT_RATIO
        # switch direction intention
        if me_bigger:
            tx, ty = player.x, player.y  # chase
        elif player_bigger:
            tx, ty = self.x - dirx * 500, self.y - diry * 500  # flee
        else:
            tx, ty = None, None

        self.change_t -= dt
        if tx is not None:
            self.heading = math.atan2(ty - self.y, tx - self.x)
        elif self.change_t <= 0:
            self.change_t = random.uniform(0.6, 2.1)
            self.heading += random.uniform(-0.8, 0.8)

        # Speed scales down with size
        size_factor = clamp(18.0 / self.r, 0.4, 1.4)
        spd = self.speed * size_factor
        self.vx = math.cos(self.heading) * spd
        self.vy = math.sin(self.heading) * spd

    def update(self, dt):
        self.x += self.vx * dt
        self.y += self.vy * dt
        # Contain in world
        if self.x < self.r:
            self.x = self.r; self.heading = math.pi - self.heading
        elif self.x > WORLD_W - self.r:
            self.x = WORLD_W - self.r; self.heading = math.pi - self.heading
        if self.y < self.r:
            self.y = self.r; self.heading = -self.heading
        elif self.y > WORLD_H - self.r:
            self.y = WORLD_H - self.r; self.heading = -self.heading

class Player(Entity):
    __slots__ = ("x", "y", "r", "mass", "color", "vx", "vy", "speed_base", "name")
    def __init__(self, x, y, r=20, name="You"):
        super().__init__(x, y, r, (80, 110, 255))
        self.speed_base = 220.0
        self.name = name

    def control(self, input_vec):
        # input_vec is normalized vector (-1..1, -1..1)
        size_factor = clamp(24.0 / self.r, 0.3, 1.25)
        spd = self.speed_base * size_factor
        self.vx = input_vec[0] * spd
        self.vy = input_vec[1] * spd

    def update(self, dt):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.x = clamp(self.x, self.r, WORLD_W - self.r)
        self.y = clamp(self.y, self.r, WORLD_H - self.r)

# ----------------------------
# UI and input
# ----------------------------
class VirtualJoystick:
    def __init__(self, screen_w, screen_h):
        self.base = pygame.Vector2(MOBILE_JOYSTICK_MARGIN + JOYSTICK_RADIUS, screen_h - MOBILE_JOYSTICK_MARGIN - JOYSTICK_RADIUS)
        self.pointer = pygame.Vector2(self.base)
        self.active = False
        self.vec = pygame.Vector2(0, 0)

    def handle_event(self, e):
        if e.type == pygame.MOUSEBUTTONDOWN:
            mx, my = e.pos
            if pygame.Vector2(mx, my).distance_to(self.base) <= JOYSTICK_RADIUS * 1.25:
                self.active = True
                self.update_pointer(mx, my)
        elif e.type == pygame.MOUSEMOTION and self.active:
            mx, my = e.pos
            self.update_pointer(mx, my)
        elif e.type == pygame.MOUSEBUTTONUP:
            self.active = False
            self.pointer.update(self.base)
            self.vec.update(0, 0)

    def update_pointer(self, mx, my):
        v = pygame.Vector2(mx, my) - self.base
        if v.length() > JOYSTICK_RADIUS:
            v.scale_to_length(JOYSTICK_RADIUS)
        self.pointer = self.base + v
        if JOYSTICK_RADIUS > 0:
            self.vec = v / JOYSTICK_RADIUS
        else:
            self.vec.update(0, 0)

    def draw(self, surf):
        # subtle bg circle
        pygame.draw.circle(surf, (220, 225, 235), self.base, JOYSTICK_RADIUS)
        pygame.draw.circle(surf, (190, 196, 210), self.base, JOYSTICK_RADIUS, 3)
        pygame.draw.circle(surf, (140, 150, 170), self.pointer, JOYSTICK_INNER)

# ----------------------------
# Game
# ----------------------------
class Game:
    def __init__(self):
        pygame.init()
        if IS_WEB:
            # Keep it simple for the browser canvas
            self.screen = pygame.display.set_mode((960, 540))  # canvas scales in-page
            pygame.display.flip()  # ensure a first canvas is presented

        else:
            flags = pygame.SCALED | pygame.RESIZABLE | pygame.DOUBLEBUF
            self.screen = pygame.display.set_mode((SCREEN_W, SCREEN_H), flags)
            pygame.display.flip()  # ensure a first canvas is presented
        pygame.display.set_caption("Agar Solo")

        self.clock = pygame.time.Clock()
        self.font = pygame.font.Font(None, 24)
        self.bigfont = pygame.font.Font(None, 64)
        self.medfont = pygame.font.Font(None, 32)


        self.reset_world()

        self.state = "HOME"  # HOME, RUNNING, GAMEOVER
        self.home_buttons = self.make_home_buttons()
        self.joystick = VirtualJoystick(SCREEN_W, SCREEN_H)

        self.dt_smooth = 1 / TARGET_FPS

    def reset_world(self):
        self.player = Player(WORLD_W / 2, WORLD_H / 2, r=22)
        # Pellets
        self.pellets = []
        for _ in range(PELLET_COUNT):
            self.pellets.append(Pellet(random.uniform(30, WORLD_W - 30), random.uniform(30, WORLD_H - 30)))
        # Bots
        self.bots = []
        for _ in range(BOT_COUNT):
            bx = random.uniform(100, WORLD_W - 100)
            by = random.uniform(100, WORLD_H - 100)
            r = random.randint(16, 28)
            self.bots.append(Bot(bx, by, r))

        self.time_alive = 0.0

    def make_home_buttons(self):
        # returns list of tuples (rect, label, action)
        return []

    def draw_grid(self, surf, camx, camy):
        step = 120
        sw, sh = surf.get_width(), surf.get_height()
        start_x = int(-camx) // step * step
        start_y = int(-camy) // step * step
        for x in range(start_x, start_x + sw + step, step):
            pygame.draw.line(surf, GRID_COLOR, (x + camx, 0), (x + camx, sh), 1)
        for y in range(start_y, start_y + sh + step, step):
            pygame.draw.line(surf, GRID_COLOR, (0, y + camy), (sw, y + camy), 1)

    def eat_logic(self):
        # Player eats pellets
        pr = self.player.r
        px, py = self.player.x, self.player.y
        ate = 0
        keep = []
        for p in self.pellets:
            if circle_overlap(px, py, pr, p.x, p.y, p.r) and self.player.mass >= p.mass * SAFE_EAT_RATIO:
                self.player.mass += p.mass * 0.9
                ate += 1
            else:
                keep.append(p)
        self.pellets = keep
        # Refill pellets slowly
        for _ in range(ate):
            self.pellets.append(Pellet(random.uniform(30, WORLD_W - 30), random.uniform(30, WORLD_H - 30)))

        # Player and bots interactions
        for b in list(self.bots):
            if circle_overlap(px, py, pr, b.x, b.y, b.r):
                if self.player.mass > b.mass * SAFE_EAT_RATIO:
                    self.player.mass += b.mass * 0.8
                    self.bots.remove(b)
                elif b.mass > self.player.mass * SAFE_EAT_RATIO:
                    # game over
                    self.state = "GAMEOVER"

        # Bot vs pellet
        for b in self.bots:
            for p in list(self.pellets):
                if circle_overlap(b.x, b.y, b.r, p.x, p.y, p.r) and b.mass >= p.mass * SAFE_EAT_RATIO:
                    b.mass += p.mass * 0.85
                    try:
                        self.pellets.remove(p)
                    except ValueError:
                        pass

        # Bot vs bot
        for i in range(len(self.bots)):
            bi = self.bots[i]
            for j in range(i + 1, len(self.bots)):
                bj = self.bots[j]
                if circle_overlap(bi.x, bi.y, bi.r, bj.x, bj.y, bj.r):
                    if bi.mass > bj.mass * SAFE_EAT_RATIO:
                        bi.mass += bj.mass * 0.8
                        bj.mass = 0.0
                    elif bj.mass > bi.mass * SAFE_EAT_RATIO:
                        bj.mass += bi.mass * 0.8
                        bi.mass = 0.0
        self.bots = [b for b in self.bots if b.mass > 0]

        # Update radii after mass changes
        self.player.r = mass_to_radius(self.player.mass)
        for b in self.bots:
            b.r = mass_to_radius(b.mass)

    def input_vector(self):
        # Desktop: if left mouse button held, steer towards mouse; else WASD/arrow
        # Mobile/touch: joystick produces vector via mouse events mapped from touch
        vec = pygame.Vector2(0, 0)
        keys = pygame.key.get_pressed()
        # Keyboard fallback
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            vec.y -= 1
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            vec.y += 1
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            vec.x -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            vec.x += 1

        # Pointer steer
        buttons = pygame.mouse.get_pressed(3)
        if buttons[0]:
            mx, my = pygame.mouse.get_pos()
            # If using joystick, ignore pointer steer in joystick area
            if pygame.Vector2(mx, my).distance_to(self.joystick.base) > JOYSTICK_RADIUS * 1.6:
                # steer to pointer relative to screen center
                sx, sy = self.screen.get_width() // 2, self.screen.get_height() // 2
                v = pygame.Vector2(mx - sx, my - sy)
                if v.length_squared() > 1:
                    vec = v.normalize()

        # Virtual joystick overrides when active
        if self.joystick.active:
            vec = pygame.Vector2(self.joystick.vec)

        # Normalize
        if vec.length_squared() > 1e-6:
            vec = vec.normalize()
        return vec.x, vec.y

    def draw_home(self):
        surf = self.screen
        surf.fill(BG_COLOR)
        title = self.bigfont.render("Agar Solo", True, TEXT_COLOR)
        hint = self.font.render("Tap Play to start. Use the joystick to move. Eat small, dodge big.", True, TEXT_COLOR)
        play = self.medfont.render("Play", True, (255, 255, 255))

        # Center layout
        cx, cy = surf.get_width() // 2, surf.get_height() // 2
        surf.blit(title, title.get_rect(center=(cx, cy - 120)))
        # Play button
        btn_rect = pygame.Rect(0, 0, 220, 66)
        btn_rect.center = (cx, cy - 20)
        pygame.draw.rect(surf, UI_ACCENT, btn_rect, border_radius=14)
        surf.blit(play, play.get_rect(center=btn_rect.center))

        # Instructions
        surf.blit(hint, hint.get_rect(center=(cx, cy + 90)))

        return btn_rect

    def draw_game(self):
        surf = self.screen
        surf.fill(BG_COLOR)
        # Camera follows player
        camx = self.player.x - surf.get_width() / 2
        camy = self.player.y - surf.get_height() / 2
        camx = clamp(camx, 0, max(0, WORLD_W - surf.get_width()))
        camy = clamp(camy, 0, max(0, WORLD_H - surf.get_height()))

        # Grid
        self.draw_grid(surf, camx, camy)

        # Pellets
        for p in self.pellets:
            if within_view(p.x, p.y, p.r, camx, camy, surf.get_width(), surf.get_height()):
                pygame.draw.circle(surf, p.color, (int(p.x - camx), int(p.y - camy)), int(p.r))

        # Bots
        for b in self.bots:
            b.draw(surf, camx, camy)

        # Player
        self.player.draw(surf, camx, camy)
        # Player outline for readability
        pygame.draw.circle(surf, (30, 40, 60), (int(self.player.x - camx), int(self.player.y - camy)), int(self.player.r), 2)

        # UI: score and time
        score = int(self.player.mass)
        txt = self.font.render(f"Mass: {score}", True, TEXT_COLOR)
        surf.blit(txt, (16, 14))
        ttxt = self.font.render(f"Time: {int(self.time_alive)}s", True, TEXT_COLOR)
        surf.blit(ttxt, (16, 42))

        # Virtual joystick
        self.joystick.draw(surf)

    def draw_gameover(self):
        surf = self.screen
        overlay = pygame.Surface(surf.get_size(), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 120))
        surf.blit(overlay, (0, 0))
        t1 = self.bigfont.render("Game Over", True, (255, 255, 255))
        t2 = self.font.render("Tap to retry", True, (240, 240, 240))
        surf.blit(t1, t1.get_rect(center=(surf.get_width() // 2, surf.get_height() // 2 - 20)))
        surf.blit(t2, t2.get_rect(center=(surf.get_width() // 2, surf.get_height() // 2 + 44)))

    def handle_events(self):
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                pygame.quit(); sys.exit(0)
            if e.type == pygame.VIDEORESIZE:
                # Rebuild joystick base on resize
                self.joystick = VirtualJoystick(e.w, e.h)

            if self.state == "HOME":
                if e.type == pygame.MOUSEBUTTONDOWN:
                    btn_rect = self.draw_home()  # to get rect aligned with current size
                    if btn_rect.collidepoint(e.pos):
                        self.state = "RUNNING"
                self.joystick.handle_event(e)  # so the base animates if user touches
            elif self.state == "RUNNING":
                self.joystick.handle_event(e)
                if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                    self.state = "HOME"
            elif self.state == "GAMEOVER":
                self.joystick.handle_event(e)
                if e.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                    self.reset_world()
                    self.state = "RUNNING"

    def update(self, dt):
        if self.state != "RUNNING":
            return
        self.time_alive += dt

        # Input
        ivx, ivy = self.input_vector()
        self.player.control((ivx, ivy))
        self.player.update(dt)

        # Bots think and move
        for b in self.bots:
            b.think(self.player, dt)
            b.update(dt)

        # Eat interactions
        self.eat_logic()

        # Keep entity caps modest
        if len(self.pellets) > PELLET_COUNT * 2:
            self.pellets = random.sample(self.pellets, PELLET_COUNT * 2)

    import asyncio

    async def run_async(self):
        while True:
            self.handle_events()

            # Timing
            dt = self.clock.tick(TARGET_FPS) / 1000.0
            self.dt_smooth = lerp(self.dt_smooth, dt, 0.2)
            dt = clamp(self.dt_smooth, 0.001, 1 / 20)

            if self.state == "RUNNING":
                self.update(dt)

            if self.state == "HOME":
                self.draw_home()
            elif self.state == "RUNNING":
                self.draw_game()
            elif self.state == "GAMEOVER":
                self.draw_game()
                self.draw_gameover()

            pygame.display.flip()
            # Yield to the browser so frames present
            await asyncio.sleep(0)

    def run_blocking(self):
        while True:
            self.handle_events()

            dt = self.clock.tick(TARGET_FPS) / 1000.0
            self.dt_smooth = lerp(self.dt_smooth, dt, 0.2)
            dt = clamp(self.dt_smooth, 0.001, 1 / 20)

            if self.state == "RUNNING":
                self.update(dt)

            if self.state == "HOME":
                self.draw_home()
            elif self.state == "RUNNING":
                self.draw_game()
            elif self.state == "GAMEOVER":
                self.draw_game()
                self.draw_gameover()

            pygame.display.flip()

if __name__ == "__main__":
    g = Game()
    if IS_WEB:
        import asyncio
        asyncio.run(g.run_async())
    else:
        g.run_blocking()