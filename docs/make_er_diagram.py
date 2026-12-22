"""Builds docs/er-diagram.png from the real Django models.

    python docs/make_er_diagram.py

Needs Graphviz (the ``dot`` program). The diagram is generated from the code,
so it cannot drift away from the database. Fields created_at and updated_at
(from AbstractBaseModel) and the translated copies (name_ru, name_kk, ...) are
left out to keep the picture readable.
"""

import html
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings.env.test")

import django  # noqa: E402

django.setup()

from django.apps import apps  # noqa: E402
from django.db import models  # noqa: E402

HIDDEN = {"created_at", "updated_at"}
HIDDEN_SUFFIXES = ("_ru", "_kk")
COLORS = {
    "users": "#dbeafe",
    "catalog": "#dcfce7",
    "cart": "#fef9c3",
    "orders": "#fee2e2",
    "payments": "#fae8ff",
    "reviews": "#ffedd5",
    "notifications": "#e0f2fe",
}


def column_type(field: models.Field) -> str:
    if isinstance(field, models.ForeignKey | models.OneToOneField):
        return f"FK -> {field.related_model.__name__}"
    kind = field.get_internal_type().replace("Field", "")
    if isinstance(field, models.CharField):
        return f"{kind}({field.max_length})"
    if isinstance(field, models.DecimalField):
        return f"Decimal({field.max_digits},{field.decimal_places})"
    return kind


def flags(field: models.Field) -> str:
    marks = []
    if field.primary_key:
        marks.append("PK")
    if field.unique and not field.primary_key:
        marks.append("unique")
    if field.null:
        marks.append("null")
    return ", ".join(marks)


def table(model: type[models.Model]) -> str:
    color = COLORS.get(model._meta.app_label, "#f3f4f6")
    rows = [f'<TR><TD COLSPAN="3" BGCOLOR="{color}"><B>{model.__name__}</B></TD></TR>']
    for field in model._meta.concrete_fields:
        name = field.name
        if name in HIDDEN or name.endswith(HIDDEN_SUFFIXES):
            continue
        cells = [name, column_type(field), flags(field)]
        bold = "<B>{}</B>" if field.primary_key else "{}"
        rows.append(
            "<TR>"
            f'<TD ALIGN="LEFT" PORT="{name}">{bold.format(html.escape(cells[0]))}</TD>'
            f'<TD ALIGN="LEFT">{html.escape(cells[1])}</TD>'
            f'<TD ALIGN="LEFT">{html.escape(cells[2])}</TD>'
            "</TR>"
        )
    body = "".join(rows)
    return (
        f'{model.__name__} [label=<<TABLE BORDER="1" CELLBORDER="0" '
        f'CELLSPACING="0" CELLPADDING="3">{body}</TABLE>>];'
    )


def build() -> str:
    local = [m for m in apps.get_models() if m.__module__.startswith("apps.")]
    lines = [
        "digraph shopora {",
        "  graph [rankdir=TB, splines=true, nodesep=0.6, ranksep=1.0, "
        'fontname="Helvetica", labelloc=t, fontsize=22, '
        'label="Shopora: database model"];',
        '  node [shape=plain, fontname="Helvetica", fontsize=11];',
        '  edge [fontname="Helvetica", fontsize=9, color="#475569"];',
    ]
    lines += [f"  {table(m)}" for m in local]
    legend = "".join(
        f'<TR><TD BGCOLOR="{color}">{name}</TD></TR>' for name, color in COLORS.items()
    )
    lines.append(
        f'  legend [label=<<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0">'
        f"<TR><TD><B>Apps</B></TD></TR>{legend}</TABLE>>];"
    )
    for model in local:
        for field in model._meta.concrete_fields:
            if isinstance(field, models.ForeignKey | models.OneToOneField):
                one = "tee" if isinstance(field, models.OneToOneField) else "crow"
                target = field.related_model.__name__
                lines.append(
                    f"  {model.__name__} -> {target} "
                    f'[label="{field.name}", dir=both, arrowtail={one}, '
                    "arrowhead=tee];"
                )
    lines.append("}")
    return "\n".join(lines)


if __name__ == "__main__":
    out = ROOT / "docs" / "er-diagram.png"
    subprocess.run(
        ["dot", "-Tpng", "-Gdpi=130", "-o", str(out)],
        input=build().encode(),
        check=True,
    )
    print(f"Written {out}")
