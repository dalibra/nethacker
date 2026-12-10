from .field_expedition import FieldExpedition
from .inner_sanctum import TowerRoute


def prepare_ritual(driver, previous, observation):
    if driver is None:
        return previous
    field = FieldExpedition(driver, observation, fresh_driver=previous is not None)
    if previous is not None:
        scout = previous.driver._agent
        field.levels = {**previous.levels, **scout.levels}
        field.known.update(previous.known)
        field.known.update(scout.inventory.item_manager.glyph_to_object)
        fighter = field.driver._agent
        manager = fighter.inventory.item_manager
        manager.glyph_to_object.update(field.known)
        manager.object_to_glyph.update({obj: glyph for glyph, obj in field.known.items()})
        fighter.last_prayer_turn = scout.last_prayer_turn
        fighter.prayer_failed = scout.prayer_failed
        fighter.prayer_hold_until = scout.prayer_hold_until
        field.wands.empty.update(previous.wands.empty)
        previous.close()
    field.tower = TowerRoute()
    field.journey.tower = field.tower
    return field
