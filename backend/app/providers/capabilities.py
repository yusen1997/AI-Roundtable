from typing import Any


MODEL_CAPABILITIES: dict[str, dict[str, Any]] = {
    "kimi": {
        "temperature": {
            "mode": "fixed",
            "value": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 2000, "min": 500, "max": 5000},
    },
    "moonshot": {
        "temperature": {
            "mode": "fixed",
            "value": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 2000, "min": 500, "max": 5000},
    },
    "deepseek": {
        "temperature": {
            "mode": "variable",
            "default": 0.7,
            "min": 0.0,
            "max": 1.5,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
    },
    "doubao": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 0.7,
            "min": 0.0,
            "max": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 2000, "min": 500, "max": 8000},
    },
    "qwen": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 0.7,
            "min": 0.0,
            "max": 2.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
    },
    "openai": {
        "temperature": {
            "mode": "fixed",
            "value": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
        "token_parameter": "max_completion_tokens",
    },
    "gpt": {
        "temperature": {
            "mode": "fixed",
            "value": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
        "token_parameter": "max_completion_tokens",
    },
    "gemini": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 0.7,
            "min": 0.0,
            "max": 2.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
    },
    "claude": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 0.7,
            "min": 0.0,
            "max": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
    },
    "anthropic": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 0.7,
            "min": 0.0,
            "max": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
    },
    "glm": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 0.7,
            "min": 0.0,
            "max": 1.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 8000},
    },
    "minimax": {
        "temperature": {
            "mode": "variable",
            "supported": True,
            "default": 1.0,
            "min": 0.0,
            "max": 2.0,
        },
        "max_tokens": {"mode": "variable", "default": 1500, "min": 500, "max": 204800},
        "token_parameter": "max_completion_tokens",
    },
}


def get_model_capabilities(
    model: str,
    provider_name: str = "",
) -> dict[str, Any]:
    """Find capabilities by case-insensitive model/provider substring."""

    model_name = model.lower()
    provider = provider_name.lower()

    for identifier, capabilities in MODEL_CAPABILITIES.items():
        if identifier.lower() in model_name:
            return capabilities

    for identifier, capabilities in MODEL_CAPABILITIES.items():
        if identifier.lower() in provider:
            return capabilities

    return {}


def adapt_request_parameters(
    *,
    model: str,
    provider_name: str,
    parameters: dict[str, Any],
) -> dict[str, Any]:
    """Apply registry rules without coupling callers to individual providers.

    The same registry shape is exposed by the model metadata API. Future
    parameters can be added without changing provider or orchestrator code.
    """

    capabilities = get_model_capabilities(
        model=model,
        provider_name=provider_name,
    )
    adapted: dict[str, Any] = {}

    for parameter_name, requested_value in parameters.items():
        if parameter_name == "temperature":
            temperature = capabilities.get("temperature", {})
            rule = {
                "type": temperature.get("mode", "variable"),
                "value": temperature.get("value"),
                "min": temperature.get("min"),
                "max": temperature.get("max"),
            }
        else:
            capability = capabilities.get(parameter_name, {})
            rule = {
                "type": capability.get("mode", "variable"),
                "value": capability.get("value"),
                "min": capability.get("min"),
                "max": capability.get("max"),
            } if capability else capabilities.get("parameter_rules", {}).get(
                parameter_name, {"type": "variable"}
            )
        rule_type = rule.get("type", "variable")

        if rule_type == "fixed":
            adapted[parameter_name] = rule["value"]
        elif rule_type == "unsupported":
            continue
        else:
            value = requested_value
            if rule.get("min") is not None:
                value = max(rule["min"], value)
            if rule.get("max") is not None:
                value = min(rule["max"], value)
            if parameter_name == "max_tokens":
                output_name = capabilities.get("token_parameter", "max_tokens")
                if output_name == "omit":
                    continue
                adapted[output_name] = value
            else:
                adapted[parameter_name] = value

    return adapted
