"""Begin the elemental journey after seeing the entrance, keeping learned item identities."""
from nle import nethack as nh
from plane_equipment import PlaneDefense


EARTH_STYLE = 'rested'
AIR_STYLE = 'lee'
FIRE_STYLE = 'ember'
WATER_STYLE = 'bubble'
ASTRAL_STYLE = 'chapel'


def choose_on_planes(bot,obs):
    depth = int(obs['blstats'][12])
    style = {-2:AIR_STYLE, -3:FIRE_STYLE, -4:WATER_STYLE, -5:ASTRAL_STYLE}.get(depth)
    entering = style and getattr(bot, '_plane_depth', None) != depth
    if bot._plane_defense is None or entering:
        if any(obs['misc']):
            return None
        from nhbot.return_rooms.postquest_home_trail import HomeTrail
        from nhbot.return_rooms.book_mission import prepare_ritual
        previous=bot._driver
        learned=bot._journey.identified or previous._agent.inventory.item_manager.glyph_to_object
        driver=type(previous)()
        driver.reset(obs)
        manager=driver._agent.inventory.item_manager
        manager.glyph_to_object.update(learned)
        manager.object_to_glyph.update({o:g for g,o in learned.items() if o.name})
        if bot._field is not None:
            bot._field.close()
        previous.close()
        for name,member in bot._drivers.items():
            if member is previous:
                bot._drivers[name]=driver
        bot._driver=driver
        bot._observed_trail=HomeTrail(True,True,True)
        bot._ritual_lift=None
        bot._field=prepare_ritual(driver,None,obs)
        bot._field.home_departed=True
        bot._plane_defense=PlaneDefense(style if entering else EARTH_STYLE)
        bot._plane_depth=depth
    key=bot._plane_defense.key(obs)
    return nh.ACTIONS.index(key) if key is not None else None
