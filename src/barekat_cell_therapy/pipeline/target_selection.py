"""Select a supported target only when its expression meets the configured floor."""

from barekat_cell_therapy.core.config import get_settings


def select_best_target(antigen_expression: dict[str, float]) -> str | None:
    """Return the highest expressed supported antigen meeting the configured threshold.

    If no supported antigen meets the floor, return None instead of silently
    selecting a below-threshold target. The threshold is a configurable software
    rule, not a clinically validated target-selection criterion.
    """
    settings = get_settings()
    eligible = {
        antigen: expression
        for antigen, expression in antigen_expression.items()
        if antigen in settings.target_antigens
        and expression >= settings.min_antigen_expression
    }
    if not eligible:
        return None
    return max(eligible, key=eligible.get)
