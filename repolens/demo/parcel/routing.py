"""Fictional dispatch routing."""

def depot_for_region(region: str) -> str:
    locations = {"north": "cedar", "south": "maple", "east": "willow", "west": "oak"}
    if region not in locations:
        raise ValueError("Unknown delivery region")
    return locations[region]
