import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSaveFile, QStandardPaths

from logreader.builtin_profiles import BUILTIN_PROFILES
from logreader.core import SearchPattern
from logreader.filter_snapshot import FilterSnapshot, PatternSnapshot
from logreader.profiles import Profile, ProfileError, ProfileStore, profile_directory
from pattern_helpers import PatternAssertions


def profile_regexes(name):
    profile = next(p for p in BUILTIN_PROFILES if p.name == name)
    return {
        rule.name: SearchPattern(rule.name, rule.text, is_regex=True, case_sensitive=rule.match_case)
        for rule in profile.filters.regex_patterns
    }


class ServiceRecoveryTests(PatternAssertions, unittest.TestCase):
    def setUp(self):
        self.rules = profile_regexes("Service failures / recovery")

    def test_progress_requires_a_retry_attempt_or_delay(self):
        self.patterns = (self.rules["Retry progress"],)
        self.assert_lines_match((
            "Retry 1 of 3", "RETRYING (2/5)", "Retrying request, attempt 2 of 4",
            "retry attempt #3", "retrying in 250ms", "will retry after 1.5 seconds",
        ), True)
        self.assert_lines_match((
            "attempt 2 of 3", "retry 0/5", "retry 3 times", "retry limit=3",
            "max_retries=5", "Retry-After: 120", "retry in progress", "retry attempt 2 succeeded",
            "Retrying (3/3) succeeded",
        ), False)

    def test_recovery_requires_a_reported_success(self):
        self.patterns = (self.rules["Successful retry"],)
        self.assert_lines_match((
            "RETRY SUCCEEDED", "retry later succeeded", "retry was successful",
            "retry attempt 2 succeeded", "Retry 2/3: successful", "Retrying (3/3) succeeded",
            "Successfully retried delivery",
            "request succeeded after 2 retries", "no retry succeeded; retry finally succeeded",
        ), True)
        self.assert_lines_match((
            "no retry succeeded", "0 retry succeeded", "if the retry succeeded", "retry failed",
            "retry was unsuccessful", "retry did not succeed", "retry success rate=0.8",
            "retry succeeded=false", '{"retry successful":false}', "request failed after 2 retries",
        ), False)


class CrashStartupTests(PatternAssertions, unittest.TestCase):
    def setUp(self):
        self.rules = profile_regexes("Crashes / startup failures")

    def test_exception_causes_require_content_and_a_recognizable_marker(self):
        self.patterns = (self.rules["Exception cause"],)
        self.assert_lines_match((
            "Caused by: java.io.IOException: broken pipe", "\tCaused by: Connection refused",
            "app-1 | Caused by: missing settings", "[ERROR] Caused by: invalid address",
            "12:34:56 ERROR worker - Caused by: com.example.Outer$InnerException: bad port",
            "   ---> System.InvalidOperationException: invalid state",
        ), True)
        self.assert_lines_match((
            "Caused by:  ", "caused by: java.io.IOException", "Caused By: bad input",
            "This was Caused by: an old setting", "at com.example.App.run(App.java:22)",
            "input ---> output", "IOException: permission denied",
        ), False)

    def test_severe_levels_require_uppercase_values_in_log_positions(self):
        self.patterns = (self.rules["Severe log levels"],)
        self.assert_lines_match((
            "FATAL", "CRITICAL:root:stopping", "[FATAL] Server stopped", "worker | CRITICAL | abort",
            "2026-04-21T09:00:00.123Z FATAL Startup aborted", "12:12:34 [main] CRITICAL stop",
            "2026-10-01 00:00:00 UTC CRITICAL exiting", "12:12:34,120 FATAL abort",
            "worker[42]: FATAL: cannot continue", "ts=123 level=FATAL", 'severityText="CRITICAL"',
            '{"log.level": "FATAL", "message": "exit"}', '{"levelname":"CRITICAL"}',
        ), True)
        self.assert_lines_match((
            "nonfatal", "non-FATAL", "critical section", "CRITICAL SECTION acquired", "FATAL_ERROR",
            "[Fatal] stopping", "level=critical", '{"level":"Critical"}', "FATAL errors=0",
            "min_level=FATAL", "INFO configuring log level: FATAL", "No CRITICAL events",
            '{"threshold":"CRITICAL"}', 'supported_levels=["WARN","FATAL","CRITICAL"]',
            "enabled_levels=[FATAL,INFO]", "INFO 10 FATAL errors", "initial log level=FATAL",
        ), False)


class RequestIdTests(PatternAssertions, unittest.TestCase):
    def setUp(self):
        self.rules = profile_regexes("Failures with request IDs")

    def test_request_identifiers_require_a_field_with_a_real_value(self):
        self.patterns = (self.rules["Request, trace or correlation ID"],)
        self.assert_lines_match((
            'request_id=abc123', '{"requestId":12345}', '"trace.id": "4bf92f3577b34da6"',
            "X-Correlation-ID: 00000000-1234-0000-0000-000000000000", "[TraceId=de45ff]",
            "Request ID: 0HMQ0:0000000A", "trace_id=null correlation_id='order-123'",
        ), True)
        self.assert_lines_match((
            "request_id=", 'requestId=""', "traceId=unknown", '{"correlationId":null}',
            "trace_id=00000000000000000000000000000000", "request-id=-", "request_id=missing",
            "request_id= ERROR Payment failed", "request_id= ERROR: missing", "request_id= status=500",
            "request_id_count=1", "request_id=not available",
            "parent_request_id=abc", "spanId=def", "GET /lookup?requestId=abc",
        ), False)

    def test_failure_levels_avoid_counters_and_duplicates_of_common_patterns(self):
        self.patterns = (self.rules["Failure levels"],)
        self.assert_lines_match((
            "ERROR request_id=abc", "error request_id=abc", "request_id=abc [ERR] Payment declined",
            "CRITICAL exiting",
            'level=error,requestId=abc', '{"level":"Error"}', 'severityText="Fatal"', "[FTL] abort",
        ), True)
        self.assert_lines_match((
            "ERROR: refused", "EXCEPTION: invalid state", "INFO request_id=abc Payment started",
            "error_count=0", "no ERROR entries", "0 ERROR events", "minimum level=ERROR",
            "FAILED=0", "requestId=ERROR", '{"error":null}',
        ), False)


class DatabaseIssuesTests(PatternAssertions, unittest.TestCase):
    def test_slow_sql_requires_at_least_one_second_and_an_execution_marker(self):
        self.patterns = (profile_regexes("Database issues")["SQL taking 1 second or more"],)
        self.assert_lines_match((
            "duration: 1000 ms  statement: SELECT 1",
            "2026-10-01 09:00:00 UTC [123] LOG:  duration: 1645.311 ms  statement: UPDATE inventory",
            "duration: 1000.000 ms  execute <unnamed>: SELECT * FROM orders WHERE id = $1",
            "duration: 12345.6 ms  execute S_1: INSERT INTO orders VALUES ($1)",
            "duration: 2100 ms  statement:",
        ), True)
        self.assert_lines_match((
            "duration: 999.999 ms  statement: SELECT 1",
            "duration: 0999.1000 ms  execute S_1: SELECT 1",
            "duration: -1000 ms  statement: SELECT 1",
            "duration: 1200 us  statement: SELECT 1",
            "duration: 1200 ms  parse S_1: SELECT 1",
            "duration: 1200 ms  bind <unnamed>: SELECT 1",
            "duration: 1200 ms",
            "request_duration: 1200 ms  statement: SELECT 1",
        ), False)


class ProfileStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = ProfileStore(self.root / "profiles")
        self.profile = Profile("Database blå", FilterSnapshot(
            enabled_patterns=("error", "database_connections"), context=17, max_lines_scanned=23456,
            combined_view=False, separate_entries=False,
            custom_patterns=(PatternSnapshot("tenant-ø", enabled=False, exclusive=True, match_case=True),),
            regex_patterns=(PatternSnapshot(r"timeout\d+", exclude=True),),
        ))

    def test_save_reload_and_update_use_one_versioned_file_with_stable_identity(self):
        self.assertFalse(self.store.directory.exists())
        self.assertEqual(self.store.load_all().profiles, ())
        self.assertFalse(self.store.directory.exists())
        path = self.store.save(self.profile)
        self.assertEqual(path.name, self.profile.profile_id + ".lrprof")
        raw = path.read_text(encoding="utf-8")
        self.assertIn("blå", raw)
        data = json.loads(raw)
        self.assertEqual(data["format"], "logreader-profile")
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["filters"], self.profile.filters.to_dict())
        reopened = ProfileStore(self.store.directory)
        self.assertEqual(reopened.load(path), self.profile)
        updated = replace(self.profile, name="Renamed", filters=replace(self.profile.filters, context=99))
        self.assertEqual(reopened.save(updated), path)
        self.assertEqual(reopened.load(path), updated)
        self.assertEqual(list(self.store.directory.iterdir()), [path])

    def test_default_location_and_override_do_not_depend_on_the_checkout(self):
        with patch.dict(os.environ, {}, clear=True), patch(
            "logreader.local_storage.QStandardPaths.writableLocation", return_value=str(self.root / "appdata"),
        ) as location:
            self.assertEqual(profile_directory(), self.root / "appdata" / "Logreader" / "profiles")
            location.assert_called_once_with(QStandardPaths.StandardLocation.GenericDataLocation)
        override = self.root / "isolated"
        with patch.dict(os.environ, {"LOGREADER_PROFILE_DIR": str(override)}), patch(
            "logreader.local_storage.QStandardPaths.writableLocation", side_effect=AssertionError("used default"),
        ):
            store = ProfileStore()
            self.assertEqual(store.save(self.profile).parent, override)
        with patch.dict(os.environ, {"LOGREADER_PROFILE_DIR": " "}):
            with self.assertRaisesRegex(ProfileError, "cannot be empty"):
                ProfileStore()

    def test_damaged_files_do_not_hide_valid_profiles_and_errors_identify_each_file(self):
        self.store.save(self.profile)
        another = Profile("Alpha", FilterSnapshot())
        self.store.save(another)
        invalid_version = self.profile.to_dict()
        invalid_version["version"] = 999
        bad_files = {
            "broken.lrprof": b"{", "encoding.lrprof": b"\xff",
            "version.lrprof": json.dumps(invalid_version).encode(),
            "empty.LRPROF": b"{}",
        }
        for name, contents in bad_files.items():
            (self.store.directory / name).write_bytes(contents)
        (self.store.directory / "unrelated.json").write_text("{}")
        (self.store.directory / "folder.lrprof").mkdir()
        result = self.store.load_all()
        self.assertEqual(result.profiles, (another, self.profile))
        self.assertEqual({error.path.name for error in result.errors}, set(bad_files))
        for error in result.errors:
            self.assertIn(error.path.name, error.message)

    def test_rejects_invalid_metadata_and_duplicate_identity(self):
        for field, value, message in (
            ("format", "other", "not a Logreader profile"), ("version", True, "version"),
            ("id", "../escape", "Profile ID"), ("name", " ", "Profile name"),
            ("name", "two\nlines", "one line"), ("filters", [], "snapshot must be an object"),
        ):
            with self.subTest(field=field):
                data = self.profile.to_dict()
                data[field] = value
                with self.assertRaisesRegex(ProfileError, message):
                    Profile.from_dict(data)
        data = self.profile.to_dict()
        del data["filters"]
        with self.assertRaisesRegex(ProfileError, "missing: filters"):
            Profile.from_dict(data)
        path = self.store.save(self.profile)
        (self.store.directory / "copy.lrprof").write_bytes(path.read_bytes())
        result = self.store.load_all()
        self.assertEqual(result.profiles, (self.profile,))
        self.assertEqual(len(result.errors), 1)
        self.assertIn("Duplicate profile ID", result.errors[0].message)

    def test_active_regex_is_validated_and_disabled_regex_is_preserved(self):
        filters = FilterSnapshot(regex_patterns=(PatternSnapshot("[", enabled=False, exclude=True),))
        profile = Profile("Disabled regex", filters)
        self.assertEqual(self.store.load(self.store.save(profile)), profile)
        data = profile.to_dict()
        data["filters"]["regex_patterns"][0]["enabled"] = True
        path = self.store.directory / "invalid.lrprof"
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ProfileError, "Invalid regex in entry 1"):
            self.store.load(path)
        with self.assertRaisesRegex(ProfileError, "Invalid regex in entry 1"):
            Profile("Invalid", FilterSnapshot(regex_patterns=(PatternSnapshot("["),)))

    def test_failed_writes_keep_the_previous_profile_and_remove_temporary_output(self):
        path = self.store.save(self.profile)
        before = path.read_bytes()
        updated = replace(self.profile, name="New name")
        for failure in ("write", "commit"):
            class FailedSaveFile(QSaveFile):
                def write(self, data):
                    if failure == "write":
                        super().write(data[:len(data) // 2])
                        return -1
                    return super().write(data)

                def commit(self):
                    self.cancelWriting()
                    return super().commit()

                def errorString(self):
                    return "Simulated disk failure"

            with self.subTest(failure=failure), patch("logreader.local_storage.QSaveFile", FailedSaveFile):
                with self.assertRaisesRegex(ProfileError, "Could not save.*Simulated disk failure"):
                    self.store.save(updated)
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(list(self.store.directory.iterdir()), [path])

    def test_io_errors_are_reported_without_creating_profiles_elsewhere(self):
        blocked = self.root / "not-a-folder"
        blocked.write_text("occupied")
        store = ProfileStore(blocked)
        with self.assertRaisesRegex(ProfileError, "Could not save profile"):
            store.save(self.profile)
        with self.assertRaisesRegex(ProfileError, "Could not read profiles folder"):
            store.load_all()
        with self.assertRaisesRegex(ProfileError, "Could not load profile 'missing.lrprof'"):
            store.load(self.root / "missing.lrprof")
        with self.assertRaisesRegex(ProfileError, "must use the .lrprof extension"):
            store.load(self.root / "settings.json")
        self.assertEqual(list(self.root.iterdir()), [blocked])

    def test_management_preserves_identity_and_uses_the_actual_profile_file(self):
        original_path = self.store.create(self.profile)
        path = original_path.rename(self.store.directory / "readable-name.lrprof")
        filters = replace(self.profile.filters, context=51)
        updated = self.store.update(self.profile, filters)
        renamed = self.store.rename(updated, "Renamed")
        self.assertEqual(renamed.profile_id, self.profile.profile_id)
        self.assertEqual(renamed.filters, filters)
        self.assertEqual(self.store.get(renamed.profile_id), renamed)
        self.assertEqual(self.store.load(path), renamed)
        self.assertEqual(list(self.store.directory.iterdir()), [path])
        self.store.delete(renamed)
        self.assertEqual(list(self.store.directory.iterdir()), [])
        with self.assertRaisesRegex(ProfileError, "no longer available"):
            self.store.update(renamed, filters)
        self.assertEqual(list(self.store.directory.iterdir()), [])

    def test_management_rejects_name_collisions_stale_records_and_ambiguous_identity(self):
        path = self.store.create(self.profile)
        before = path.read_bytes()
        with self.assertRaisesRegex(ProfileError, "name already exists"):
            self.store.create(Profile(" DATABASE BLÅ ", FilterSnapshot()))
        with self.assertRaisesRegex(ProfileError, "already exists"):
            self.store.create(replace(self.profile, name="Same ID"))
        another = Profile("Other", FilterSnapshot())
        self.store.create(another)
        with self.assertRaisesRegex(ProfileError, "name already exists"):
            self.store.rename(self.profile, "other")
        self.assertEqual(path.read_bytes(), before)
        current = replace(self.profile, filters=replace(self.profile.filters, context=88))
        self.store.save(current)
        for operation in (lambda: self.store.update(self.profile, FilterSnapshot()),
                          lambda: self.store.rename(self.profile, "Rename"),
                          lambda: self.store.delete(self.profile)):
            with self.assertRaisesRegex(ProfileError, "has changed"):
                operation()
            self.assertEqual(self.store.load(path), current)
        duplicate = self.store.directory / "duplicate.lrprof"
        duplicate.write_bytes(path.read_bytes())
        with self.assertRaisesRegex(ProfileError, "Multiple files"):
            self.store.delete(current)
        self.assertTrue(path.exists())
        self.assertTrue(duplicate.exists())

    def test_delete_failure_preserves_the_saved_profile(self):
        path = self.store.create(self.profile)
        with patch.object(Path, "unlink", side_effect=PermissionError("Access denied")):
            with self.assertRaisesRegex(ProfileError, "Could not delete.*Access denied"):
                self.store.delete(self.profile)
        self.assertEqual(self.store.load(path), self.profile)
