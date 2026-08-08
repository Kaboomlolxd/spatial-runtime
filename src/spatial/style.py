from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

DEFAULT_PRESETS: dict[str, dict[str, dict[str, Any]]] = {
    "stroke": {
        "ink": {
            "stroke": "#17131f",
            "stroke_width": 2.5,
            "stroke_linecap": "round",
            "stroke_linejoin": "round",
        },
        "soft": {"stroke": "#514a57", "stroke_width": 1.5, "opacity": 0.85},
        "none": {"stroke": "none"},
    },
    "fill": {
        "flat": {"fill": "#d9d9d9"},
        "none": {"fill": "none"},
        "paper": {"fill": "#fffaf2"},
        "shadow": {"fill": "#1f2430", "opacity": 0.25},
    },
    "taper": {
        "strong": {"stroke_linecap": "round", "data_taper": "strong"},
        "subtle": {"stroke_linecap": "round", "data_taper": "subtle"},
    },
    "variation": {
        "organic": {"stroke_linecap": "round", "data_variation": "organic"},
        "precise": {"shape_rendering": "geometricPrecision"},
    },
    "outline": {
        "soft": {"stroke": "#514a57", "stroke_width": 1.5},
        "bold": {"stroke": "#17131f", "stroke_width": 4},
        "none": {"stroke": "none"},
    },
}


@dataclass(slots=True)
class StyleSheet:
    presets: dict[str, dict[str, dict[str, Any]]] = field(
        default_factory=lambda: {
            category: {name: dict(values) for name, values in options.items()}
            for category, options in DEFAULT_PRESETS.items()
        }
    )

    def register(self, category: str, name: str, **values: Any) -> None:
        self.presets.setdefault(category, {})[name] = values

    def resolve(self, **intents: Any) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for category, choice in intents.items():
            if category in self.presets:
                try:
                    result.update(self.presets[category][str(choice)])
                except KeyError as exc:
                    raise KeyError(
                        f"Unknown semantic style {category}={choice!r}"
                    ) from exc
            else:
                result[category] = choice
        return result


DEFAULT_STYLES = StyleSheet()
