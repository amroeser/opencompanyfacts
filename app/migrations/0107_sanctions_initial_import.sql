-- Sanctions change log (app/sanctions/store.py): the entries of a list's first import (or of a list switched on later)
-- were on the list before this instance read it. They are recorded as 'initial_import' instead of 'added' with the day
-- of the import, and /v1/sanctions/changes leaves them out by default. The rows already written are corrected by the
-- same rule: the 'added' rows of each list's first run day become 'initial_import'.
-- Applied with lock_timeout and retries by app.worker migrate.
alter table sanctions_changes drop constraint if exists sanctions_changes_change_check;
alter table sanctions_changes add constraint sanctions_changes_change_check
  check (change in ('added', 'removed', 'modified', 'relisted', 'initial_import'));
update sanctions_changes c set change = 'initial_import'
 where c.change = 'added'
   and c.changed_on = (select min(f.changed_on) from sanctions_changes f where f.list_key = c.list_key);
