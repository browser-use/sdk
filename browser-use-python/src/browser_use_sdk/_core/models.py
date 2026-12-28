from __future__ import annotations

import pydantic


class BaseModel(pydantic.BaseModel):
    """Base of each SDK model: a validation error names the field and the error type, not the value, which can be a private ``cdpUrl``."""

    model_config = pydantic.ConfigDict(hide_input_in_errors=True)
