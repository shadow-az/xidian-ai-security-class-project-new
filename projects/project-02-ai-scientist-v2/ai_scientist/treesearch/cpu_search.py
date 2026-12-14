"""Dependency-free validation search and ablations for serial CPU experiments."""
from types import SimpleNamespace


def best_by_validation(nodes):
    return max(nodes, key=lambda n: n.metric)


class AblationIdea:
    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description


def search(features, budget, evaluate):
    """Expand the best open node one feature at a time. Score each subset once."""
    if not 1 <= budget <= 2**len(features):
        raise ValueError("Invalid search budget")
    nodes, frontier, seen = [], [], set()

    def visit(parent, added, enabled):
        number = len(nodes)+1
        score = evaluate(number, parent, added, enabled)
        node = SimpleNamespace(number=number, features=enabled, metric=score)
        nodes.append(node)
        frontier.append(node)
        seen.add(frozenset(enabled))

    visit(None, None, ())
    while frontier and len(nodes)<budget:
        parent = best_by_validation(frontier)
        if parent.metric >= 1:
            break
        frontier.remove(parent)
        for feature in features:
            subset = (*parent.features, feature)
            if frozenset(subset) in seen:
                continue
            visit(parent.number, feature, subset)
            if len(nodes)>=budget:
                break
    return best_by_validation(nodes)


def ablations(features):
    for feature in features:
        yield (AblationIdea(feature, "移除"+feature),
               tuple(f for f in features if f!=feature))
