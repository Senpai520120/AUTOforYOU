"""Marks for admin actions, read by the action buttons of the object page."""


def has_own_page(action):
    """The action asks for a reason or a confirmation itself, so its button needs no browser confirmation."""
    action.has_own_page = True
    return action
