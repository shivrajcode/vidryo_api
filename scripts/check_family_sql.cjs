// Isolated PostgreSQL smoke test. Pass the path to an installed PGlite package.
const { PGlite } = require(process.argv[2]);
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.join(__dirname, "../supabase/migrations");
async function main() {
  const db = new PGlite();
  await db.exec(
    "create schema auth; create table auth.users(id uuid primary key);create role anon;create role authenticated;create role service_role;",
  );
  for (const file of fs.readdirSync(root).filter((name) => name.endsWith(".sql")).sort()) {
    await db.exec(
      fs
        .readFileSync(path.join(root, file), "utf8")
        .replace("create extension if not exists pgcrypto;", ""),
    );
  }
  const id = (n) => "00000000-0000-4000-8000-" + String(n).padStart(12, "0");
  await db.exec(`insert into schools(id,name,code) values('${id(1)}','School','A');
    insert into auth.users values('${id(2)}');
    insert into profiles(id,school_id,role,full_name) values('${id(2)}','${id(1)}','student','Fixture');
    insert into classes(id,school_id,name,academic_year) values('${id(4)}','${id(1)}','Eight','2083');
    insert into students(id,school_id,profile_id,student_code,full_name,class_id) values('${id(3)}','${id(1)}','${id(2)}','S','Fixture','${id(4)}');
    insert into attendance_records(school_id,student_id,class_id,date,status) values('${id(1)}','${id(3)}','${id(4)}',(now() at time zone 'Asia/Kathmandu')::date,'absent');
    insert into fee_invoices(school_id,student_id,title,amount,due_date) values('${id(1)}','${id(3)}','Fee',100,current_date);
    select generate_family_alerts('${id(1)}');select generate_family_alerts('${id(1)}');`);
  assert.equal((await db.query("select * from notifications")).rows.length, 2);
  await db.exec(`insert into auth.users values('${id(7)}');
    insert into profiles(id,school_id,role,full_name) values('${id(7)}','${id(1)}','school_admin','Admin');
    insert into notice_drafts(school_id,created_by,title,body,audience) values('${id(1)}','${id(7)}','Notice','Message','all');
    update notice_drafts set status='review';update notice_drafts set status='approved',approved_by='${id(7)}';update notice_drafts set status='published';`);
  assert.equal((await db.query("select * from notices")).rows.length, 1);
  await db.exec(`insert into auth.users values('${id(5)}');
    insert into profiles(id,school_id,role,full_name) values('${id(5)}','${id(1)}','teacher','Teacher');
    insert into staff_members(id,school_id,profile_id,full_name,designation) values('${id(6)}','${id(1)}','${id(5)}','Teacher','Teacher');
    insert into students(school_id,student_code,full_name,class_id) values('${id(1)}','S2','Second fixture','${id(4)}');
    update students set enrolled_on='2026-12-01'; insert into school_attendance_days values('${id(1)}','2026-12-21',true,'10:00'); update classes set class_teacher_id='${id(6)}'; delete from attendance_records;`);
  await assert.rejects(db.exec("delete from notice_drafts where status='published'"), /Only drafts/);
  await assert.rejects(db.exec("update notice_drafts set status='draft'"), /Invalid notice transition/);
  const access = await db.query("select has_function_privilege('service_role','generate_missing_register_alerts(uuid,timestamp)','execute') as enabled, has_table_privilege('authenticated','notice_drafts','update') as editable");
  assert.deepEqual(access.rows[0], {enabled: false, editable: false});
  const missing = "select generate_missing_register_alerts('" + id(1) + "',timestamp '2026-12-21 10:01')";
  await db.exec("select generate_family_alerts('" + id(1) + "')");
  assert.equal((await db.query("select * from notifications where type='attendance_not_marked'")).rows.length, 0);
  const beforeCutoff = missing.replace("10:01", "09:59");
  assert.equal((await db.query(beforeCutoff)).rows[0].generate_missing_register_alerts, 0);
  await db.exec(missing);
  await db.exec(missing);
  assert.equal(
    (
      await db.query(
        "select * from notifications where type='attendance_not_marked'",
      )
    ).rows.length,
    1,
  );
  const alerts = await db.query(
    "select recipient_profile_id,body,student_id from notifications where type='attendance_not_marked'",
  );
  assert.equal(alerts.rows[0].recipient_profile_id, id(5));
  assert.match(alerts.rows[0].body, /2 missing/);
  assert.equal(alerts.rows[0].student_id, null);
  await db.exec("update notices set expires_at=now()-interval '1 minute'");
  assert.equal(
    (await db.query("select * from family_published_notices")).rows.length,
    0,
  );
  await db.exec(
    "delete from notifications where type='attendance_not_marked';update school_attendance_days set is_school_day=false",
  );
  await db.exec(missing);
  assert.equal(
    (
      await db.query(
        "select * from notifications where type='attendance_not_marked'",
      )
    ).rows.length,
    0,
  );
  await db.close();
  console.log(
    "Family SQL migration, absence, fees, retry deduplication and publication passed.",
  );
}
main().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
