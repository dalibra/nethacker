"""Use the character screen when NetHack replaces the Valkyrie's welcome message."""
from functools import lru_cache
import importlib.util
from pathlib import Path


@lru_cache(maxsize=1)
def identity_reader():
    path=Path(__file__).resolve().parent/'a368/roles.py'
    spec=importlib.util.spec_from_file_location('_generalist_starting_attributes',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def opening_route(obs, identity, routes):
    if identity is not None:
        return routes.get(identity,'a368')
    status=bytes(obs['tty_chars'][-2]).lower()
    if b'the stripling ' not in status or b' lawful ' not in status:
        return 'a368'
    possible=identity_reader().identity(obs)
    if possible=='val-dwa-law-fem':
        return 'valkyrie_campaign'
    if possible and possible.count('-')==3:
        return 'a368'
    return None


def attributes_route(obs):
    return 'valkyrie_campaign' if identity_reader().attributes_identity(obs)=='val-dwa-law-fem' else 'a368'


class CharacterProbe:
    def __init__(self, observation):
        self.initial={k:v.copy() for k,v in observation.items()}
        self.requested=False
        self.held=None

    def step(self, wrapper, obs, load):
        from nle import nethack as nh
        request=nh.ACTIONS.index(nh.Command.ATTRIBUTES)
        if not self.requested:
            self.requested=True
            return request
        if self.held is not None:
            first=self.held
            wrapper._opening=None
            return first
        wrapper._agent=load(attributes_route(obs))
        wrapper._agent.reset(self.initial)
        first=int(wrapper._agent.act(self.initial))
        self.initial=None
        if first==request:
            wrapper._opening=None
            return wrapper._agent.act(obs)
        self.held=first
        return nh.ACTIONS.index(nh.Command.ESC)
