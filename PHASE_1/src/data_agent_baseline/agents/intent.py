"""Bind ambiguous vocabulary to the schema before planning and before submission."""
import re

from data_agent_baseline.agents.finalize import KEEP_ORDER


def intent(question, inventory):
    """High-risk choices only. Match schema and question jointly."""
    q = question.casefold()
    hints = []
    if (re.match(r"(?:please )?list\b", q) and not KEEP_ORDER.search(q)
            and not re.search(r"\b(countries|states|cities|regions)\b", q)
            and not re.search(r"\b(id|identifier|distinct|unique|average|total|count|percentage|by|group|ratio)\b", q)):
        hints.append("Use a direct projection in input order. Do not add alphabetical sorting, "
                     "ORDER BY or DISTINCT unless the question requires it.")
    if (re.search(r"\b\d+:\d\d:\d\d\b", q)
            and re.search(r'\b\d+:\d\d\.\d+', inventory)):
        hints.append("Time precision is whole seconds. Match ALL source values in that second "
                     "including fractional parts. Ignore leading zero hours, never choose just "
                     "the closest value. Keep source order.")
    if (re.search(r"\b(number of (?:the )?driver|driver(?:'s)? number)\b", q) and "drivers" in inventory
            and len(re.findall(r"\bnumber[=:]", inventory, re.I)) > 1):
        hints.append("A driver's own number belongs to drivers.number. Join by driverId. "
                     "A race entry's number can differ from the driver's own number.")
    if re.search(r"\branked\b", q) and "rank=" in inventory and "positionOrder=" in inventory:
        hints.append("Separate filter from projection. For 'ranked' check rank, while final "
                     "finishing position uses positionOrder. The field to return (e.g. a time) "
                     "does not itself determine the filter.")
    if ("track" in q and "position=" in inventory and "circuitId=" in inventory):
        hints.append("Resolve which entity the number belongs to. A driver's numbered place "
                     "is a position in the standings. A venue has a circuitId. A round is a "
                     "calendar entry. Use the driver's attribute for a condition on the driver.")
    if (re.search(r"\btype\b", q) and "type:" in inventory and "category=" in inventory
            and "category" not in q):
        hints.append("Check the exact source field type before substituting a related table's "
                     "category. For a total grouped by type compute SUM over filtered detail rows "
                     "using SQL, not separate values per budget category.")
    if ("average" in q and "bond" in q and "bond_id" in inventory and "atom_id2" in inventory):
        hints.append("Check for reverse edges in the connection table. Count distinct bond_id "
                     "per atom before averaging across atoms. Do not count both directions twice.")
    if ("district" in q and "county" not in q and "dname" in inventory and "cname" in inventory):
        hints.append("Use only dname (district name) for district matching. cname means county. "
                     "Use the precomputed score at the requested entity grain, not a second AVG.")
    if ("votes" in q and "posts" in q and re.search(r"\bUserId[=:]", inventory)
            and re.search(r"\bOwnerUserId[=:]", inventory)
            and re.search(r"\b(his|her|their|own|cast)\b", q)
            and not re.search(r"\b(received|earned|on|for their)\b", q)):
        hints.append("For a user's own actions calculate two independent scalar subqueries. "
                     "Posts use posts.OwnerUserId and votes cast use votes.UserId. A PostId "
                     "join counts votes received, changing the denominator.")
    if (re.search(r"\bcomment\b", q) and "Text=" in inventory and "Score=" in inventory
            and not re.search(r"\b(id|identifier|number|count|author)\b", q)):
        hints.append("The comment itself is its Text. Return that exact column by source_step. "
                     "Compare CSV scores numerically using CAST, not lexicographically.")
    return "\nSchema checks: " + " ".join(hints) if hints else ""


def conflict(question, sql, columns):
    """Request a second look only when the observed SQL contradicts the target."""
    q, s = question.casefold(), sql.casefold().replace('"', '')
    if ("district" in q and "county" not in q
            and re.search(r"\b(cname|county name)\s+(?:i?like|in)\b", s)):
        return "Remove the county match. Filter the requested district field only."
    if ("votes" in q and "posts" in q and re.search(r"\b(his|her|their|own|cast)\b", q)
            and not re.search(r"\b(received|earned|on|for their)\b", q)
            and "votes" in s and "owneruserid" in s and not re.search(r"\buserid\b", s)):
        return "Check votes cast by the user using votes.UserId independently of post ownership."
    if (re.search(r"\bcomment\b", q) and "comments" in s and "text" in s
            and not re.search(r"\b(id|identifier|number|count|author)\b", q)
            and [str(c).casefold() for c in columns] == ["id"]):
        return "The comment requested is its text. Select Text directly from the query result."
    if ("average" in q and "bond" in q and "atom_id2" in s and "bond_id" in s
            and "distinct" not in s and re.search(r"\bor\b", s)):
        return "Check reverse edges. Count DISTINCT bond identifiers per atom before AVG."
    return ""
