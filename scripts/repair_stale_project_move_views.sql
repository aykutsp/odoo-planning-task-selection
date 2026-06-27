-- Optional emergency repair for Odoo Studio views created while duplicate Project fields existed.
-- Run only if Planning cannot open before the module update can execute.

UPDATE ir_ui_view
   SET active = false
 WHERE model IN ('planning.slot', 'planning.slot.template', 'planning.recurrency')
   AND active = true
   AND arch_db::text ILIKE '%project_id%'
   AND arch_db::text ILIKE '%position="move"%'
   AND (
       arch_db::text LIKE '%field[@name=''project_id''][2]%' OR
       arch_db::text LIKE '%field[@name=''project_id''][3]%' OR
       arch_db::text LIKE '%field[@name=''project_id''][4]%' OR
       arch_db::text LIKE '%field[@name=''project_id''][5]%' OR
       arch_db::text LIKE '%field[@name="project_id"][2]%' OR
       arch_db::text LIKE '%field[@name="project_id"][3]%' OR
       arch_db::text LIKE '%field[@name="project_id"][4]%' OR
       arch_db::text LIKE '%field[@name="project_id"][5]%'
   );
