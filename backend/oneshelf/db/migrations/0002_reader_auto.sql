-- reader_pages.mode / fit gain 'auto' (decided by the reader per work, device and format) and it becomes the default.
-- Until now 'vertical' and 'width' were the defaults AND were read by the client as that same heuristic, so a
-- stored whole object holding them carries no explicit choice: rewrite exactly those two values to 'auto'.
UPDATE profile_settings
SET value_json = json_set(
        value_json,
        '$.mode', CASE WHEN json_extract(value_json, '$.mode') = 'vertical' THEN 'auto' ELSE json_extract(value_json, '$.mode') END,
        '$.fit',  CASE WHEN json_extract(value_json, '$.fit')  = 'width'    THEN 'auto' ELSE json_extract(value_json, '$.fit')  END
    )
WHERE key = 'reader_pages' AND json_valid(value_json) AND json_type(value_json) = 'object';
