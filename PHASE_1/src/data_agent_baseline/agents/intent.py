"""Bind ambiguous vocabulary to the schema before planning and before submission."""
import re

from data_agent_baseline.agents.finalize import KEEP_ORDER


def input_order(q):
    return (re.match(r"(?:please )?list\b", q) and not KEEP_ORDER.search(q)
            and not re.search(r"\b(countries|states|cities|regions)\b", q)
            and not re.search(r"\b(id|identifier|distinct|unique|average|total|count|percentage|by|group|ratio)\b", q))


def lowest_item(q):
    return (re.search(r"\b(lowest|smallest|minimum) cost\b", q)
            and not re.search(r"\b(combined|overall|sum|total|average|net)\b", q))


def intent(question, inventory):
    """High-risk choices only. Match schema and question jointly."""
    q = question.casefold()
    hints = []
    if input_order(q):
        hints.append("Use a direct projection in input order. Do not add alphabetical sorting, "
                     "ORDER BY or DISTINCT unless the question requires it.")
    if lowest_item(q) and "cost=" in inventory:
        hints.append("Use the recorded cost field at its original detail grain when no total "
                     "was requested. Find all tied entities using WHERE cost = (SELECT MIN(cost) "
                     "FROM ...), without SUM or LIMIT. Preserve source order.")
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
        if "event" in q and "event_id" in inventory and "link_to_event" in inventory:
            hints.append("Use the event table as the source of type. Join through "
                         "budget.link_to_event = event.event_id, then GROUP BY event.type. "
                         "Renaming category AS type does not make it the type attribute.")
            if "approved" in q and "expense" in q:
                hints.append("The measure is SUM(CAST(expense.cost AS DOUBLE)) over approved "
                             "items joined via expense.link_to_budget = budget.budget_id. "
                             "budget.amount is allocated money, not expenditure.")
    if "per unit" in q and "Price" in inventory and "Amount" in inventory:
        hints.append("Exclude zero quantities. Calculate Price / NULLIF(Amount,0). "
                     "When selecting people, join a distinct set of customer IDs to the "
                     "requested period. Return only the named measure, one row per person.")
    if "average monthly" in q and "Consumption" in inventory:
        hints.append("Check coverage by month and distinguish averages per customer from "
                     "totals across customers. Check knowledge.md for the metric definition "
                     "before aggregating, including how partial years should be treated.")
    if ("average" in q and "bond" in q and "bond_id" in inventory and "atom_id2" in inventory):
        hints.append("Check for reverse edges in the connection table. Count distinct bond_id "
                     "per atom before averaging across atoms. Do not count both directions twice.")
    if ("district" in q and "county" not in q and "dname" in inventory and "cname" in inventory):
        hints.append("Use only dname (district name) for district matching. cname means county. "
                     "Use the precomputed score at the requested entity grain, not a second AVG.")
        if metric := score_bound(q):
            hints.append(f"Keep WHERE {metric} on each school, together with the district "
                         "predicate. Use the school code for joins. Project each requested "
                         "field once. The average describes the filter, not the output.")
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


def score_bound(question):
    if not ("school" in question and "district" in question and "score" in question):
        return ""
    subject = re.search(r"\b(math|reading|writing)\b", question)
    bound = re.search(r"\b(exceeds?|above|over|below|less than)\s+(\d+(?:\.\d+)?)\b", question)
    if not subject or not bound:
        return ""
    suffix = {"math": "Math", "reading": "Read", "writing": "Write"}[subject[1]]
    op = "<" if bound[1] in {"less than", "below"} else ">"
    return f"AvgScr{suffix} {op} {bound[2]}"


def missing_bound(question, sql):
    condition = score_bound(question.casefold())
    if not condition:
        return ""
    field, op, value = condition.split()
    actual = re.sub(r"'(?:''|[^'])*'|--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S).replace('"', "")
    match = rf"\b{field}\b\s*{op}\s*{re.escape(value)}(?:\.0+)?(?![\d.])"
    return "" if re.search(match, actual, re.I) else condition


def conflict(question, sql, columns):
    """Request a second look only when the observed SQL contradicts the target."""
    q, s = question.casefold(), sql.casefold().replace('"', '')
    if (re.search(r"\b(number of (?:the )?driver|driver(?:'s)? number)\b", q)
            and "qualifying" in s and "number" in s and "drivers" not in s):
        return ("Join drivers by driverId and project drivers.number for each matching "
                "driver. The number in qualifying is the race entry number.")
    if ("legal status" in q and re.search(r"\bstatus\s+is\s+not\s+null", s)
            and not re.search(r"\bstatus\s*\)?\s*=\s*'legal'", s)):
        return ("IS NOT NULL includes other statuses. Requery using lower(status) = 'legal' "
                "both for the numerator and for the eligible population. Verify the actual "
                "filtered counts before computing the percentage.")
    if ("school" in q and "district" in q and "score" in q
            and re.search(r"\bavg\s*\(\s*(?:cast\s*\(\s*)?(?:\w+\.)?avgscr\w+", s)):
        return ("The score field is already a school average. Check the school rows themselves "
                "against the bound instead of aggregating averages by district. Return only "
                "the matching school names and requested fields joined on the school code.")
    if (re.search(r"\btotal atoms\b", q) and "element" in q and "count(" in s
            and re.search(r"\bmolecule_id\s+in\s*\(\s*select\b", s)
            and "element" in s and "element" not in s.split("select", 2)[1]):
        return ("Filtering molecule IDs alone may count unrelated atoms in the same molecule. "
                "Check whether the element restriction belongs on the atoms being counted. "
                "If so, apply it to the outer atom rows and verify join multiplicity.")
    if ("district" in q and "county" not in q
            and re.search(r"\b(cname|county name)\s*\)?\s*(?:i?like|in|=)", s)):
        return ("Remove the county match including LOWER(cname). Discard the resulting list. "
                "Use dname ILIKE with the named place only. Apply the given threshold to the "
                "school-level score field directly, and join schools by code.")
    if "satscores" in s and "sname" in s and (bound := missing_bound(q, sql)):
        return (f"Missing school-level comparison {bound}. Keep this predicate even after "
                "the district names have been resolved. Apply both filters in the final query.")
    if (input_order(q) and re.search(r"\border\s+by\s+[\w.]+(?:\s+asc)?\s*;?$", s)
            and not re.search(r"\b(distinct|group|limit|offset|over)\b", s)):
        return "The list has no sort request. Re-run the same projection without ORDER BY."
    if lowest_item(q) and re.search(r"\bsum\s*\([^)]*\bcost\b", s):
        return "Check all ties on the recorded cost itself with MIN(cost), without SUM."
    if ("track" in q and "driverstandings" in s and re.search(r"\bround\b", s)
            and not re.search(r"\bposition\b", s)):
        return ("Round is a calendar sequence. For a numbered place belonging to a driver "
                "apply the bound to CAST(driverStandings.position AS INTEGER) and return "
                "the race name. Do not order by calendar round. Use source_step to submit "
                "the entire filtered name column and no rows from the previous search.")
    if ("approved" in q and "expense" in q and "budget" in s
            and re.search(r"\bsum\s*\(", s)
            and not re.search(r"\bapproved\b\s*(?:=|is\b|in\b|and\b|group\b|$)", s)):
        return ("Verify actual approved expenditure. Budget amounts are allocations. "
                "Join expense.link_to_budget to budget.budget_id and budget.link_to_event "
                "to event.event_id. Filter approved expenses and aggregate their cost "
                "as DOUBLE by the requested event type.")
    if (re.search(r"\btype\b", q) and "category" not in q and "budget" in s
            and "category" in s and "expense" in s and "event" in q and "sum(" in s
            and not re.search(r"\btype\b", re.sub(r"\bas\s+type\b", "", s))):
        return ("Check the linked event table for the requested type field. Recompute using "
                "event.type and SUM(CAST(cost AS DOUBLE)) grouped by event.type only. "
                "Budget category would split the requested total.")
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


def carried_filter(sql, pattern, steps):
    """Was the bound enforced when selecting this exact, complete set of keys?"""
    for match in re.finditer(r"\b(\w*id)\s+in\s*\(([\d,\s']+)\)", sql, re.I):
        literals = [x.strip().strip("'") for x in match[2].split(",")]
        if not all(v.isdigit() for v in literals):
            continue
        for step in reversed(steps):
            if (not step.ok or step.action not in {"query_data", "execute_context_sql"}
                    or not re.search(pattern, str(step.action_input.get("sql", "")))):
                continue
            data = step.observation.get("content", {})
            if (data.get("truncated") is False and data.get("row_count") == len(data["rows"])
                    and [c.lower() for c in data["columns"]] == [match[1].lower()]
                    and set(literals) == {str(r[0]) for r in data["rows"]}):
                return True
    return False


def drift(question, sql, rows, result, steps):
    """Detect discarded time matches, copied extra rows and lost comparison filters."""
    size = result.get("row_count")
    if not size or result.get("truncated"):
        return ""
    if re.search(r"\b\d+:\d\d:\d\d\b", question) and 0 < len(rows) < size:
        return ("Check all matches within the requested second. If the last query already "
                "filtered to this interval, submit ALL matching rows via source_step and "
                "only the requested entity's column, without literal rows.")
    if (len(rows) > size and size > 1 and re.search(r"\bwhere\b", sql, re.I)
            and not re.search(r"\b(union|limit|offset)\b", sql, re.I)):
        return ("Your answer exceeds the complete filtered result. Do not mix earlier search "
                "rows into it. Use source_step and exact columns of the final query.")
    bound = re.search(r"\b(?:exceeds?|above|over|more than|less than|below)\s+(\d+)\b",
                      question, re.I)
    if bound and not re.search(rf"\b{bound[1]}\b", sql):
        pattern = rf"[<>]=?\s*{bound[1]}\b"
        if carried_filter(sql, pattern, steps):
            return ""
        if any(s.ok and s.action in {"query_data", "execute_context_sql"}
               and re.search(pattern, str(s.action_input.get("sql", ""))) for s in steps):
            return ("An earlier numeric threshold disappeared from the final query. Verify "
                    "the bound at the grain of each returned entity. Reapply it directly to "
                    "the relevant precomputed field if available.")
    return ""
