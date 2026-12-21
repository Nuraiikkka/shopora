from .models import Category


def get_descendant_ids(category_id: int) -> list[int]:
    """Ids of all nested subcategories of the given category."""
    found: list[int] = []
    frontier = [category_id]
    while frontier:
        frontier = list(
            Category.objects.filter(parent_id__in=frontier).values_list("id", flat=True)
        )
        found.extend(frontier)
    return found
