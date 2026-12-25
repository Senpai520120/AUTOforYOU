"""What shipment tracking holds about a person, erased with the account (users.services.anonymize_user)."""


def erase_user_data(user) -> None:
    user.watched_shipments.clear()
