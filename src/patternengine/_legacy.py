from abc import ABC, abstractmethod
from types import SimpleNamespace

import glm
import pygame

from glm import vec2
from pgcooldown import Cooldown

__all__ = [
    'Bullet',
    'Factory',
    'POMS',
    'Mutator',
    'AccelerationMutator',
    'AimTargetMutator',
    'AlignWithAccelerationMutator',
    'AlignWithMomentumMutator',
    'AlignWithTargetMutator',
    'BounceMutator',
    'MomentumMutator',
    'SpinMutator',
    'TurnMutator',
    'WorldMutator',
    'LifetimeMutator',
]


class POMS:
    """Container for (P)osition, (O)rientation, (M)omentum, (S)pin.

    :param position: The object's position in 2D space
    :param orientation: The object's orientation in degrees, defaults to 0
    :param momentum: The linear momentum (a.k.a. speed) of the object in 2D space
    :param spin: The angular momentum of the object (a.k.a. rotation speed)

    This object is used in many classes to manage position and motion.  It's
    used by `Bullet`, `Factory`, `Ring` and `Fan`.

    The class itself doesn't contain any methods, but it provides a defined
    interface for all mutators below.
    """

    def __init__(self, position, orientation=0, momentum=None, spin=0, max_speed=0, max_spin=0):
        self.position = glm.vec2(position)
        self.orientation = orientation
        self.momentum = glm.vec2(momentum) if momentum else glm.vec2()
        self.spin = spin
        self.max_speed = max_speed
        self.max_spin = max_spin

    def __repr__(self):
        return f'{__class__}({repr(self.position)}, {self.orientation}, {repr(self.momentum)}, {self.spin})'


class Factory:
    """A bullet pattern factory.

    :param bullet_source: A preconfigured bullet source.  See above.
    :parm sprite_factory: A callback that creates a sprite from a position and momentum vector.
    :param poms: Optional (P)osition, (O)rientation, (M)omentum and (S)pin object for the Factory.

    The `Factory` will take the emit signals from a `BulletSource` and call a
    sprite factory for every emitted bullet.

    The sprite factory will receive a position and a momentum vector from the
    Factory.  By default, the position vector of the Ring will be centered at
    `(0, 0)`.  If the Factory has a POMS attribute (see below), its position
    will be added to the position vector from the `Ring`.

    The momentum vector will be normalized (set to length 0), and needs to be
    scaled up with the required bullet speed by the sprite factory.  If the
    `Factory` has a `POMS` attribute with `orientation`, the momentum vector
    for the bullet will be rotated by that amount.

    If the `Factory` has a `POMS` attribute with momentum, that is passed as
    `factory_momentum` kwarg to the sprite factory.

    To pre-configure a sprite factory, use a partial that feeds in all
    required settings, or write a an appropriate wrapper function.

    Besides a `POMS`, the `Factory` will also accept a list of mutators that
    can modify the `POMS` e.g. move or rotate the Factory across the screen.
    """

    def __init__(self, bullet_source, sprite_factory, poms=None, mutators=None):
        self.bullet_source = bullet_source
        self.sprite_factory = sprite_factory
        self.poms = poms if poms else POMS(vec2(), 0, vec2(), 0)
        self.mutators = MutatorStack()
        if mutators:
            for m in mutators:
                self.mutators.add(m)

    def update(self, dt):
        self.mutators.run(dt)

        angle = glm.radians(self.poms.orientation)

        for position, momentum in next(self.bullet_source):
            if angle:
                position = glm.rotate(position, angle)
                momentum = glm.rotate(momentum, angle)
            self.sprite_factory(position + self.poms.position,
                                momentum, factory_momentum=self.poms.momentum)


class RSAImage:
    cache = {}
    stats = SimpleNamespace(hits=0, misses=0)
    images = set()

    def __init__(self, rotate_chunk=5, scale_chunk=1, alpha_chunk=5):
        self.r_chunk = lambda r: self.chunk(r, rotate_chunk)
        self.s_chunk = lambda s: round(s, scale_chunk)
        self.a_chunk = lambda a: self.chunk(a, alpha_chunk)
        self.tag = lambda i, r, s, a: f'{id(i)}-{r}-{s}-{a}'

    def clear(self):
        self.cache.empty()

    def __set__(self, inst, image):
        inst._rsai_base_image = image
        tag = self.tag(image, 0, 1, 255)
        self.cache[tag] = image

    def __get__(self, inst, cls):
        base_image = inst._rsai_base_image
        self.images.add(id(base_image))
        rotate = self.r_chunk(inst.poms.orientation) if hasattr(inst, 'poms') else 0
        scale = self.s_chunk(inst.scale) if hasattr(inst, 'scale') else 1
        alpha = self.a_chunk(inst.alpha) if hasattr(inst, 'alpha') else 255

        tag = self.tag(base_image, rotate, scale, alpha)
        if tag not in self.cache:
            self.stats.misses += 1
            self.cache[tag] = self.generate(base_image, rotate, scale, alpha)
        else:
            self.stats.hits += 1

        inst.rect = self.cache[tag].get_rect(center=inst.rect.center)
        return self.cache[tag]

    def chunk(self, val, chunksize):
        return ((val + chunksize // 2) // chunksize) * chunksize if chunksize else val

    def generate(self, base_image, rotate, scale, alpha):
        image = base_image
        if rotate:
            image = pygame.transform.rotate(image, rotate)

        if scale != 1:
            image = pygame.transform.smoothscale_by(image, scale)

        if alpha != 255:
            if image is base_image:
                image = base_image.copy()
            image.set_alpha(alpha)

        return image


class Bullet(pygame.sprite.Sprite):

    image = RSAImage()

    def __init__(self, image, poms, *groups, world=None):
        super().__init__(*groups)

        self.image = image
        self.poms = poms
        self.rect = image.get_rect(center=poms.position)

        self.mutators = MutatorStack()
        self.world = world

    def update(self, dt):
        for m in list(self.mutators.values()): m(dt)

        self.rect.center = self.poms.position


class Mutator(ABC):
    """The base class for mutators.

    :param parent: The object that the mutator will manipulate

    Mutators are classes that modify attributes in their parent instance.

    A mutator e.g. in a sprite that has a POMS attribute for position and
    speed, a mutator can be used to add the POMS' momentum vector to the
    position vector every frame.

    The initial version only gets a reference to the parent object in the
    `__init__`.  This is mandatory.  Also calling `super().__init__(parent)`
    is mandatory.  Everything beyond that is responsibility of the derived
    child class.
    """

    def __init__(self, parent):
        self.parent = parent

    @abstractmethod
    def __call__(self, dt):
        """Run the mutator

        Mutator objects are called with delta time as only parameter.

        Parameters
        ----------
        dt: float
            delta time since last frame in miliseconds

        Returns
        -------
        None
        """
        ...


class MutatorStack(dict):
    """The mutator stack for an object that has a POMS attribute.

    The MutatorStack is nothing more than a dict that has an additional `run` method.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(**kwargs)
        if args:
            self.add(*args)

    def run(self, *args, **kwargs):
        """Run all mutators with *args, **kwargs passed into them."""
        for m in self.values():
            m(*args, **kwargs)

    def add(self, *args):
        for arg in args:
            if arg is None: continue
            if isinstance(arg, dict):
                self.update(arg)
            elif isinstance(arg, (list, tuple, set)):
                for mutator in arg:
                    self[type(mutator)] = mutator
            else:
                self[type(arg)] = arg


class MomentumMutator(Mutator):
    """Update a POMS' position attribute by its momentum.

    :param parent: The parent object
    :param poms: The attribute **name** of the POMS attribute in the parent class

    """

    def __init__(self, parent, poms='poms'):
        super().__init__(parent)
        self.poms = poms

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)

        if poms.max_speed:
            poms.position += clamp(poms.momentum, poms.max_speed) * dt
        else:
            poms.position += poms.momentum * dt


class SpinMutator(Mutator):
    def __init__(self, parent, poms='poms'):
        super().__init__(parent)
        self.poms = poms

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)
        if poms.max_spin:
            poms.orientation = (poms.orientation + min(poms.spin, poms.max_spin) * dt) % 360
        else:
            poms.orientation = (poms.orientation + poms.spin * dt) % 360


class AlignWithMomentumMutator(Mutator):
    def __init__(self, parent, poms='poms'):
        super().__init__(parent)
        self.poms = poms

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)
        poms.orientation = glm.degrees(glm.atan2(*poms.momentum) - glm.half_pi())


class TurnMutator(Mutator):
    def __init__(self, parent, poms='poms'):
        super().__init__(parent)
        self.poms = poms

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)
        phi = glm.radians(poms.spin)
        max_phi = glm.radians(poms.max_spin)
        if poms.max_spin:
            poms.momentum = glm.rotate(poms.momentum, min(phi, max_phi) * dt)
        else:
            poms.momentum = glm.rotate(poms.momentum, phi * dt)


class AimTargetMutator(Mutator):
    def __init__(self, parent, target, ppoms='poms', tpoms=None):
        super().__init__(parent)
        self.target = target
        self.ppoms = ppoms
        self.tpoms = tpoms if tpoms else ppoms

    def __call__(self, dt):
        ppoms = getattr(self.parent, self.ppoms)
        tpoms = getattr(self.target, self.tpoms)

        p0 = ppoms.position
        p1 = tpoms.position
        v = p1 - p0
        angle = glm.degrees(glm.atan2(v.x, v.y) - glm.half_pi())

        if ppoms.max_spin:
            ppoms.orientation += min(angle, ppoms.max_spin) * dt
        else:
            ppoms.orientation = angle


class AlignWithTargetMutator(Mutator):
    def __init__(self, parent, target, ppoms='poms', tpoms=None):
        super().__init__(parent)
        self.target = target
        self.ppoms = ppoms
        self.tpoms = tpoms if tpoms else ppoms

    def __call__(self, dt):
        if not self.mode: return

        ppoms = getattr(self.parent, self.ppoms)
        tpoms = getattr(self.target, self.tpoms)

        p0 = ppoms.position
        p1 = tpoms.position
        v = p1 - p0
        angle = glm.atan2(*v)

        if ppoms.max_spin:
            ppoms.momentum = glm.rotate(ppoms.momentum,
                                        glm.radians(min(angle, ppoms.max_spin) * dt))
        else:
            ppoms.momentum = glm.rotate(ppoms.momentum, angle * dt)


class AccelerationMutator(Mutator):
    def __init__(self, parent, acceleration, poms='poms'):
        super().__init__(parent)
        self.poms = poms
        self.acceleration = acceleration

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)
        poms.momentum += self.acceleration * dt


class AlignWithAccelerationMutator(Mutator):
    def __init__(self, parent, poms='poms'):
        super().__init__(parent)
        self.poms = poms

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)
        accel = self.parent.mutators[AccelerationMutator].acceleration

        poms.orientation = glm.degrees(glm.atan2(*accel) - glm.half_pi())


class WorldMutator(Mutator):
    def __init__(self, parent, world, poms='poms'):
        super().__init__(parent)
        self.world = world
        self.poms = poms

    def __call__(self, dt):
        poms = getattr(self.parent, self.poms)
        if not self.world.collidepoint(poms.position):
            # Remove circular referencing of parent in the mutators
            self.parent.mutators.clear()
            self.parent.kill()


class LifetimeMutator(Mutator):
    def __init__(self, parent, lifetime):
        super().__init__(parent)
        self.lifetime = Cooldown(lifetime)

    def __call__(self, dt):
        if self.lifetime.cold():
            # Remove circular referencing of parent in the mutators
            self.parent.mutator.clear()
            self.parent.kill()


class BounceMutator(Mutator):
    def __init__(self, parent, world):
        super().__init__(parent)
        self.world = world

    def __call__(self, dt):
        position = self.parent.poms.position
        momentum = self.parent.poms.momentum

        if position.x > self.world.right:
            position.x = 2 * self.world.right - position.x
            momentum.x = -momentum.x
        elif position.x < self.world.left:
            position.x = -position.x
            momentum.x = -momentum.x
        if position.y > self.world.bottom:
            position.y = 2 * self.world.bottom - position.y
            momentum.y = -momentum.y
        elif position.y < self.world.top:
            position.y = -position.y
            momentum.y = -momentum.y


def scale_to(v: vec2, l: float):
    return glm.normalize(v) * l


def scale_by(v: vec2, f: float):
    return glm.normalize(v) * glm.length(v) * f


def clamp(v: vec2, l: float):
    return v if glm.length(v) <= l else glm.normalize(v) * l
