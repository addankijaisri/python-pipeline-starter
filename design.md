

# Rejects Table – Reason Codes

| Reason Code | Meaning |
|---|---|
| CREATED_MISSING | Created date is empty |
| CREATED_INVALID | Created date has an invalid format |
| CLOSED_INVALID | Closed date has an invalid format |
| CLOSED_BEFORE_CREATED | Closed date is earlier than created date |
| TEST_ROW | Ticket is marked as TEST |
| AREA_MISSING | Area field is empty |
| AREA_UNKNOWN | Area is not recognised |
| CATEGORY_UNKNOWN | Ticket category is not recognised |
| STRUCTURE_INVALID | Row does not have the required columns |

## Rejects Table

Every rejected row must contain:
- Original row data
- Source file name
- Reason code

Invalid rows must never be silently deleted or corrected.