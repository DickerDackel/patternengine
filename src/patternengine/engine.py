from collections.abc import Generator

import glm

from itertools import cycle

from pgcooldown import Cooldown
from glm import vec2

from patternengine.rings import _arc_cycle


__all__ = ['BulletSource', 'Fan', 'Heartbeat', 'Stack']


class Heartbeat:
    """A generator for emit signals to be used with ``BulletSource``

    :param duration: The duration of a full cycle of emits in seconds.
    :param pattern: A string containing on/off character symbols.  *On* is
        represented by ``#``, all other characters are considered *off*.

    The following will create emit signals on seconds 1, 2, 3, 5, and 9 over a
    10 second interval::

        Heartbeat(10, '###.#...#.')

    """

    def __init__(self, duration: float, pattern: str = '#') -> Generator[bool]:
        self.cooldown = Cooldown(duration / len(pattern), cold=True)
        self.c = cycle(pattern)

    def __iter__(self):
        return self

    def __next__(self):
        if self.cooldown.hot():
            return False

        self.cooldown.reset(wrap=True)
        return next(self.c) == '#'


class BulletSource:
    """A generator to emit lists of bullet coordinates.

    :param bullets: Number of bullets to create in a single emit event.
    :param ring: A ``Ring`` instance.
    :param heartbeat: A ``Heartbeat`` instance.
    :param aim: Optional, the rotation angle of the bullet source.
    :param max_emits: An optional hard limit on the number of emits
    :raises StopIteration: When max_emits is given and reached
    """

    def __init__(self, bullets, ring, heartbeat, aim=0, max_emits=0):
        self.bullets = bullets
        self.ring = ring
        self.heartbeat = heartbeat
        self.aim = aim
        self.max_emits = max_emits
        self.emits = 0

    def __iter__(self):
        return self

    def __next__(self):
        if self.max_emits and self.emits >= self.max_emits:
            raise StopIteration

        if not next(self.heartbeat):
            return []

        res = []
        remaining = self.max_emits - self.emits if self.max_emits else self.bullets
        for i in range(min(self.bullets, remaining)):
            if self.max_emits and self.emits >= self.max_emits:
                break

            # Count blanks, but don't add them to res
            if not (bullet := next(self.ring)):
                continue

            offset, momentum = bullet
            if self.aim:
                phi = glm.radians(self.aim)
                res.append((glm.rotate(offset, phi),
                            glm.rotate(momentum, phi)))
            else:
                res.append((offset, momentum))

            self.emits += 1

        return res


class Stack:
    """Stack an emitted ring.

    :param bullet_source: The preconfigured bullet source, consisting of a
        ring and a heartbeat. See above.
    :param height: The height of the stack
    :param gain: The factor to upscale the momentum for each level in the
        stack.  The higher the gain, the further the emitted bullets spread
        out along their flight path.
    :param exponential: If the gain is applied exponential or constant (see below)

    The `Stack` instance replaces the `BulletSource` as interface.

    For every bullet the `bullet_source` emits, the `Stack` will will instead
    launch `height` bullets from the same position, each with a slight offset
    in momentum.

    This results in a stack of bullets that emit from a single point, but then
    spread out in the direction of their momentum.

    There are two methods the `gain` can be applied.

    The default works like _compound interest_ in finance, where the gain **
    stack index is multiplied with the momentum.  A good value here would be
    1.05, scaling every bullet in the stack 5% higher than the previous one.

    The other method just multiplies the gain with the stack index and adds
    that to the momentum.  The comparable amount of gain to the above method
    would be 0.05, but the comparability breaks apart the higher the stack
    grows.
    """

    def __init__(self,
                 bullet_source: BulletSource,
                 height: int = 3,
                 gain: float = 1.0,
                 exponential: bool = True) -> Generator[list[tuple[vec2, vec2]]]:
        self.bullet_source = bullet_source
        self.height = height
        self.gain = gain
        self.exponential = exponential

    def __iter__(self):
        return self

    def __next__(self):
        res = []
        for position, momentum in next(self.bullet_source):
            nrm = glm.normalize(momentum)

            for i in range(self.height):
                if self.exponential:
                    gain = self.gain ** i
                    print(f'{gain=}')
                    res.append((vec2(position), momentum * gain))
                else:
                    print(f'{self.gain * i=}')
                    gain = i * self.gain * nrm
                    res.append((vec2(position), momentum + gain))
        return res


class Fan:
    """Fan out an emitted ring.

    :param bullet_source: The preconfigured bullet source, consisting of a
        ring and a heartbeat. See above.
    :param arc: The angle width of the fan, centered around the initial bullet position.
    :param segments: The number of segments the fan is split into.

    Instead of increasing the number of bullets per ring emit, bullets can be
    fanned out over an angle.  So this is the "horizontal" counterpart to the
    "vertical" stack.

    It gets one emit from a bullet source and copies it a given number of
    times.  The fan is centered around the initially emitted bullet.  The
    `arc` of the fan is split um into `steps` pieces.

    .. note:: Pass the `Fan` instance to the `Factory` instead of the
        `BulletSource`. A `Stack` can also be fanned out.
    """

    def __init__(self, bullet_source, arc, segments):
        self.bullet_source = bullet_source
        self.arc = arc
        self.segments = segments

        self.arc = _arc_cycle(arc, segments)

    def __iter__(self):
        return self

    def __next__(self):
        res = []
        for position, momentum in next(self.bullet_source):
            for degrees, _ in zip(self.arc, range(self.segments)):
                phi = glm.radians(degrees)
                res.append((glm.rotate(position, phi),
                            glm.rotate(momentum, phi)))
        return res
