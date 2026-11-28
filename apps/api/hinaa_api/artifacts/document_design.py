"""Art direction shared by the PDF and editable Word renderers."""
from typing import Literal

from pydantic import BaseModel


class DocumentDesign(BaseModel):
    layout: Literal["editorial", "workbook", "poster"] = "editorial"
    palette: Literal["indigo", "botanical", "berry", "ocean", "amber", "mono"] = "indigo"

    @property
    def colors(self) -> tuple[str, str, str]:
        # Ink, accent and paper. Ink is always dark enough for white lettering.
        return {
            "indigo": ("302650", "8159B4", "F1EDF9"),
            "botanical": ("173F35", "43856A", "E6F3E9"),
            "berry": ("681C43", "C63871", "FBE9F1"),
            "ocean": ("103C53", "158694", "E2F4F4"),
            "amber": ("553417", "C07620", "FFF1D7"),
            "mono": ("242424", "555555", "EFEFEF"),
        }[self.palette]
