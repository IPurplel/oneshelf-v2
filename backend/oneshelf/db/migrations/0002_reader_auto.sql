-- reader_pages.mode / fit gain 'auto' (decided by the reader per work, device and format) and it becomes the default.
-- Until now 'vertical' and 'width' were the defaults AND were read by the client as that same heuristic, so a
-- stored whole object holding them carries no explicit choice: rewrite exactly those two values to 'auto'.
-- One guarded statement per key: a key that is missing is never created (json_set would otherwise write null).
UPDATE profile_settings
SET value_json = json_set(value_json, '$.mode', 'auto')
WHERE key = 'reader_pages' AND json_valid(value_json) AND json_type(value_json) = 'object'
  AND json_extract(value_json, '$.mode') = 'vertical';

UPDATE profile_settings
SET value_json = json_set(value_json, '$.fit', 'auto')
WHERE key = 'reader_pages' AND json_valid(value_json) AND json_type(value_json) = 'object'
  AND json_extract(value_json, '$.fit') = 'width';
