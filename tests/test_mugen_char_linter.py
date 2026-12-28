import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import mugen_char_linter as linter


class ParsingTests(unittest.TestCase):
    def test_remove_tagged_lines_deletes_only_linter_tagged_lines(self):
        content = (
            '; [CNS Unknown Parameter] mystery = 1\n'
            '; [AIR Garbage Line] stray text\n'
            '; [User Note] keep this\n'
        )
        output, count = linter.remove_tagged_lines(content)
        self.assertEqual(
            output,
            '; [User Note] keep this\n',
        )
        self.assertEqual(count, 2)

    def test_strip_comment_preserves_semicolon_in_quotes(self):
        self.assertEqual(
            linter.strip_comment('text = "a;b" ; comment'),
            'text = "a;b"',
        )

    def test_split_key_value_ignores_nested_equals(self):
        self.assertEqual(
            linter.split_key_value('value = ifelse(var(0) = 1, 2, 3)'),
            ('value', 'ifelse(var(0) = 1, 2, 3)'),
        )

    def test_garbage_requires_top_level_equals(self):
        self.assertTrue(linter.is_garbage_line('stray text'))
        self.assertFalse(linter.is_garbage_line('[Unknown Section]'))
        self.assertFalse(linter.is_garbage_line('value = ifelse(a = b, 1, 0)'))

    def test_state_header_rewrite_preserves_comment_spacing(self):
        result, changed = linter.rewrite_state_header(
            '  [state 99,  foo]   ; keep this spacing', '10'
        )
        self.assertTrue(changed)
        self.assertEqual(result, '  [State 10, foo]   ; keep this spacing')


class CnsProcessingTests(unittest.TestCase):
    def test_prune_dedupe_and_invalid_value_in_tag_mode(self):
        content = (
            '[Statedef 1]\n'
            'type = S\n'
            '[State 99]\n'
            'type = Trans\n'
            'trans = bogus\n'
            'alpha = 1\n'
            'alpha = 2\n'
            'not_a_real_key = 3\n'
        )
        output, log, stats = linter.process_file(
            content, True, True, True, False, 'tag', True
        )
        self.assertIn('; [CNS Invalid Value] trans = bogus', output)
        self.assertIn('; [CNS Duplicate Parameter] alpha = 2', output)
        self.assertIn('; [CNS Unknown Parameter] not_a_real_key = 3', output)
        self.assertIn('[State 1]', output)
        self.assertEqual(stats['invalid_values_removed'], 1)
        self.assertEqual(stats['duplicates_removed'], 1)
        self.assertEqual(stats['pruned'], 1)
        self.assertEqual(len(log), 3)

    def test_postype_none_is_valid_on_explod_helper_projectile(self):
        # Confirmed in engine; doc omits none on Helper/Projectile.
        for ctrl in ('Explod', 'ModifyExplod', 'Helper', 'Projectile'):
            src = f'[Statedef 200]\n[State 200, 1]\ntype = {ctrl}\npostype = none\ntrigger1 = 1\n'
            _, _, stats = linter.process_file(src, True, True, True, True, 'comment', True)
            self.assertEqual(stats['invalid_values_removed'], 0, ctrl)

    def test_negative_state_persistent_is_removed(self):
        content = (
            '[Statedef -2]\n'
            '[State -2, a]\n'
            'type = VarSet\n'
            'trigger1 = 1\n'
            'var(1) = 1\n'
            'persistent = 0\n'
            '[Statedef 200]\n'
            '[State 200, b]\n'
            'type = VarSet\n'
            'trigger1 = 1\n'
            'var(1) = 1\n'
            'persistent = 0\n'
        )
        output, log, stats = linter.process_file(
            content, True, True, False, False, 'tag', True, True
        )
        self.assertIn('; [CNS Negative-State Persistent] persistent = 0', output)
        self.assertEqual(output.count('persistent = 0'), 2)  # State 200 one kept as-is
        self.assertEqual(stats['negative_persistent_removed'], 1)
        self.assertEqual(len(log), 1)

    def test_negative_persistent_uses_state_header_without_statedef(self):
        content = '[State -1, a]\ntype = Null\ntrigger1 = 1\npersistent = 0\n'
        output, _, stats = linter.process_file(
            content, False, False, False, False, 'delete', False, True
        )
        self.assertNotIn('persistent', output)
        self.assertEqual(stats['negative_persistent_removed'], 1)

    def test_negative_persistent_off_keeps_line(self):
        content = '[Statedef -3]\n[State -3]\ntype = Null\ntrigger1 = 1\npersistent = 0\n'
        output, _, stats = linter.process_file(
            content, True, True, True, False, 'comment', True, False
        )
        self.assertIn('\npersistent = 0\n', output)
        self.assertEqual(stats['negative_persistent_removed'], 0)

    def test_garbage_can_be_deleted_without_affecting_headers(self):
        content = '[Statedef 0]\nstray\n[State 0]\nvalue = 1\n'
        output, _, stats = linter.process_file(
            content, False, False, False, True, 'delete'
        )
        self.assertNotIn('stray', output)
        self.assertIn('[State 0]', output)
        self.assertEqual(stats['garbage_lines_handled'], 1)

    def test_invalid_removal_mode_is_runtime_error(self):
        with self.assertRaises(ValueError):
            linter.process_file('', False, False, False, False, 'invalid')

    def test_normalize_values_rewrites_loose_first_letters(self):
        content = (
            '[Statedef 200]\n'
            'type = sausage ; keep me\n'
            'movetype=unicorn\n'
            '[State 200, a]\n'
            'type = Explod\n'
            'postype = fluffy\n'
            '[State 200, b]\n'
            'type = Explod\n'
            'postype = p2potato\n'
            '[State 200, c]\n'
            'type = HitDef\n'
            'animtype = llama\n'
            'ground.type = hippo\n'
            '[State 200, d]\n'
            'type = StateTypeSet\n'
            'statetype = cheese\n'
        )
        output, log, stats = linter.process_file(
            content, False, False, False, False, 'comment', False, False, True
        )
        self.assertIn('type = S ; keep me\n', output)
        self.assertIn('movetype=U\n', output)
        self.assertIn('postype = front\n', output)
        self.assertIn('postype = p2\n', output)
        self.assertIn('animtype = light\n', output)
        self.assertIn('ground.type = high\n', output)
        self.assertIn('statetype = C\n', output)
        self.assertEqual(stats['values_normalized'], 7)
        self.assertTrue(all('[CNS Normalized Value]' in line for line in log))

    def test_normalize_values_is_off_by_default(self):
        content = '[State 1]\ntype = Explod\npostype = fluffy\n'
        output, log, stats = linter.process_file(
            content, False, False, False, False, 'comment'
        )
        self.assertEqual(output, content)
        self.assertEqual(stats['values_normalized'], 0)

    def test_normalize_values_leaves_valid_spellings_alone(self):
        content = (
            '[Statedef 200]\ntype = s\nmovetype = Idle\nphysics = stand\n'
            '[State 1]\ntype = Explod\npostype = Front\n'
            '[State 2]\ntype = Explod\npostype = P2\n'
            '[State 3]\ntype = HitDef\nanimtype = Up\n'
        )
        output, log, stats = linter.process_file(
            content, False, False, False, False, 'comment', False, False, True
        )
        self.assertEqual(output, content)
        self.assertEqual(stats['values_normalized'], 0)

    def test_normalize_values_skips_negative_statedef_and_bad_letters(self):
        content = (
            '[Statedef -1]\ntype = stnd\n'
            '[State -1, a]\ntype = HitDef\nanimtype = zzz\n'
        )
        output, log, stats = linter.process_file(
            content, False, False, False, False, 'comment', False, False, True
        )
        self.assertEqual(output, content)
        self.assertEqual(stats['values_normalized'], 0)

    def test_normalize_values_does_not_rewrite_removed_duplicates(self):
        content = (
            '[State 1]\ntype = Explod\npostype = front\npostype = fluffy\n'
        )
        output, log, stats = linter.process_file(
            content, False, True, False, False, 'comment', False, False, True
        )
        self.assertIn('; postype = fluffy', output)
        self.assertEqual(stats['values_normalized'], 0)
        self.assertEqual(stats['duplicates_removed'], 1)
    def test_hitflag_maybe_is_dropped_but_behavior_stays_in_each_mode(self):
        content = '[State 1]\ntype = HitDef\nhitflag = MAYBE ; c\nguardflag = ha\n'
        for mode in ('comment', 'delete', 'tag'):
            out, log, stats = linter.process_file(
                content, False, False, False, False, mode,
                do_clean_invalid_flags=True
            )
            self.assertEqual(stats['invalid_flags_cleaned'], 1)
            self.assertEqual(stats['invalid_values_removed'], 0)
            self.assertIn('[CNS Invalid Flag]', log[0])
            self.assertIn('hitflag = MA ; c\n', out)
            self.assertIn('guardflag = ha\n', out)
        out, _, _ = linter.process_file(
            content, False, False, False, False, 'comment',
            do_clean_invalid_flags=True
        )
        self.assertIn('; hitflag = MAYBE ; c\nhitflag = MA ; c\n', out)
        out, _, _ = linter.process_file(
            content, False, False, False, False, 'delete',
            do_clean_invalid_flags=True
        )
        self.assertNotIn('MAYBE', out)
        out, _, _ = linter.process_file(
            content, False, False, False, False, 'tag',
            do_clean_invalid_flags=True
        )
        self.assertIn('; [CNS Invalid Flag] hitflag = MAYBE ; c\nhitflag = MA ; c\n', out)

    def test_hitflag_spaces_commas_valid_and_all_invalid_are_left_alone(self):
        content = (
            '[State 1]\ntype = HitDef\nhitflag = M, A F\nguardflag = BROKEN\n'
            '[State 2]\ntype = ReversalDef\nhitflag = -P+\n'
        )
        out, log, stats = linter.process_file(
            content, False, False, False, False, 'comment',
            do_clean_invalid_flags=True
        )
        self.assertEqual(out, content)
        self.assertEqual(stats['invalid_flags_cleaned'], 0)

    def test_hitflag_cleanup_needs_its_own_toggle_and_known_type(self):
        content = '[State 1]\ntype = HitDef\nhitflag = MAYBE\n'
        out, _, stats = linter.process_file(
            content, True, True, True, False, 'comment', True, True, True
        )
        self.assertEqual(out, content)
        other = '[State 1]\ntype = Explod\nhitflag = MAYBE\n'
        out, _, stats = linter.process_file(
            other, False, False, False, False, 'comment',
            do_clean_invalid_flags=True
        )
        self.assertEqual(out, other)

    def _clean_flags(self, content, mode='comment'):
        return linter.process_file(
            content, False, False, False, False, mode,
            do_clean_invalid_flags=True
        )

    def test_attr_bad_item_is_dropped_but_behavior_stays_in_each_mode(self):
        content = '[State 1]\ntype = HitDef\nattr = S, NA, OOPS, SA ; c\n'
        for mode in ('comment', 'delete', 'tag'):
            out, log, stats = self._clean_flags(content, mode)
            self.assertEqual(stats['invalid_flags_cleaned'], 1)
            self.assertEqual(stats['invalid_values_removed'], 0)
            self.assertIn('[CNS Invalid Flag]', log[0])
            self.assertIn("'OOPS, SA'", log[0])
            self.assertIn('attr = S, NA ; c\n', out)
        out, _, _ = self._clean_flags(content, 'comment')
        self.assertIn('; attr = S, NA, OOPS, SA ; c\nattr = S, NA ; c\n', out)
        out, _, _ = self._clean_flags(content, 'delete')
        self.assertNotIn('OOPS', out)
        out, _, _ = self._clean_flags(content, 'tag')
        self.assertIn(
            '; [CNS Invalid Flag] attr = S, NA, OOPS, SA ; c\nattr = S, NA ; c\n', out)

    def test_attr_malformed_item_and_missing_comma_are_dropped(self):
        for value, kept in (
            ('S, NA, STNOPE, HP', 'S, NA'),
            ('S, NA_OOPS', 'S'),
            ('S, NA WHOOPS', 'S, NA'),
            ('S, NA, HP,, ST', 'S, NA, HP'),
            ('S, NA, NOPE', 'S, NA'),
            ('SCA OOPS, NA', 'SCA'),
        ):
            out, _, stats = self._clean_flags(
                '[State 1]\ntype = HitDef\nattr = %s\n' % value)
            self.assertEqual(stats['invalid_flags_cleaned'], 1, value)
            self.assertIn('\nattr = %s\n' % kept, out, value)

    def test_attr_keys_and_controllers_in_scope(self):
        for ctrl, key in (
            ('HitDef', 'attr'), ('Projectile', 'attr'), ('ReversalDef', 'attr'),
            ('ReversalDef', 'reversal.attr'), ('HitBy', 'value'),
            ('HitBy', 'value2'), ('NotHitBy', 'value'), ('NotHitBy', 'value2'),
            ('HitOverride', 'attr'),
        ):
            content = '[State 1]\ntype = %s\n%s = S, NA, OOPS\n' % (ctrl, key)
            out, _, stats = self._clean_flags(content)
            self.assertEqual(stats['invalid_flags_cleaned'], 1, (ctrl, key))
            self.assertIn('\n%s = S, NA\n' % key, out, (ctrl, key))

    def test_attr_left_alone_cases(self):
        for content in (
            # bad state letter: engine load error, lint only
            '[State 1]\ntype = HitDef\nattr = X, NA, OOPS\n',
            # valid, with harmless trailing commas and whitespace
            '[State 1]\ntype = HitDef\nattr = S, NA,  \n',
            '[State 1]\ntype = HitBy\nvalue = SCA, NA, ST, HP,\n',
            # nothing would be left
            '[State 1]\ntype = HitDef\nattr = , NOPE\n',
            # attr is an expression in the trigger
            '[State 1]\ntype = ChangeState\ntriggerall = HitDefAttr = S, NA, OOPS\n',
            # not an attr key for this controller
            '[State 1]\ntype = Explod\nattr = S, NA, OOPS\n',
            '[State 1]\ntype = HitDef\nvalue = S, NA, OOPS\n',
        ):
            out, _, stats = self._clean_flags(content)
            self.assertEqual(out, content)
            self.assertEqual(stats['invalid_flags_cleaned'], 0)

    def test_attr_cleanup_needs_its_own_toggle(self):
        content = '[State 1]\ntype = HitDef\nattr = S, NA, OOPS\n'
        out, _, stats = linter.process_file(
            content, True, True, True, False, 'comment', True, True, True
        )
        self.assertEqual(out, content)

    def test_attr_duplicate_keeps_first_and_cleans_only_that(self):
        content = ('[State 1]\ntype = HitDef\nattr = S, NA, OOPS\n'
                   'attr = S, NA, NOPE\n')
        out, _, stats = linter.process_file(
            content, False, True, False, False, 'comment',
            do_clean_invalid_flags=True
        )
        self.assertEqual(stats['invalid_flags_cleaned'], 1)
        self.assertEqual(stats['duplicates_removed'], 1)
        self.assertIn('attr = S, NA\n; attr = S, NA, NOPE\n', out)

    def test_normalize_values_handles_original_per_removal_mode(self):
        content = '[State 1]\ntype = Explod\npostype = fluffy ; c\n'
        out, log, _ = linter.process_file(
            content, False, False, False, False, 'comment', False, False, True
        )
        self.assertIn('; postype = fluffy ; c\npostype = front ; c\n', out)
        self.assertIn('original commented out', log[0])
        out, log, _ = linter.process_file(
            content, False, False, False, False, 'tag', False, False, True
        )
        self.assertIn('; [CNS Normalized Value] postype = fluffy ; c\npostype = front ; c\n', out)
        out, log, _ = linter.process_file(
            content, False, False, False, False, 'delete', False, False, True
        )
        self.assertNotIn('fluffy', out)
        self.assertIn('postype = front ; c\n', out)
        self.assertIn('original deleted', log[0])

class CmdAndAirTests(unittest.TestCase):
    def test_cmd_dedupe_is_scoped_to_each_block(self):
        content = (
            '[Command]\nname = a\nname = b\n\n'
            '[Command]\nname = a\ncommand = ~D, DF_a\n'
        )
        output, _, stats = linter.process_cmd_file(content, False, True, 'comment')
        self.assertIn('; name = b', output)
        self.assertIn('[Command]\nname = a\ncommand = ~D, DF_a', output)
        self.assertEqual(stats['cmd_duplicates_removed'], 1)

    def test_air_duplicate_action_comments_header_and_body(self):
        content = (
            '[Begin Action 1]\n'
            '1,0,0,0,1\n'
            '[Begin Action 1]\n'
            '2,0,0,0,1\n'
        )
        output, _, stats = linter.process_air_file(
            content, True, False, False, False, 'comment'
        )
        self.assertIn('; [Begin Action 1]', output)
        self.assertIn('; 2,0,0,0,1', output)
        self.assertEqual(stats['duplicate_actions_removed'], 1)

    def test_air_fallthrough_is_baked(self):
        content = '[Begin Action 1]\n[Begin Action 2]\n1,0,0,0,1\n'
        output, _, stats = linter.process_air_file(
            content, False, True, True, False, 'comment'
        )
        self.assertIn('[Begin Action 1]\n1,0,0,0,1', output)
        self.assertEqual(stats['empty_actions_baked'], 1)
        self.assertEqual(stats['empty_actions_flagged'], 0)


class FileOperationTests(unittest.TestCase):
    def test_ikemen_detection_requires_key_in_info_section(self):
        with tempfile.TemporaryDirectory() as directory:
            def_path = Path(directory) / 'fighter.def'
            def_path.write_text(
                '[Files]\nikemenversion = 1.0\n'
                '[iNfO]\nIkemenVersion = 1.0 ; engine version\n',
                encoding='utf-8',
            )
            self.assertTrue(linter.is_ikemen_def(str(def_path)))

            def_path.write_text(
                '[Files]\nikemenversion = 1.0\n'
                '[Info]\n; ikemenversion = 1.0\nname = Fighter\n',
                encoding='utf-8',
            )
            self.assertFalse(linter.is_ikemen_def(str(def_path)))

    def test_def_discovery_orders_state_files_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def_path = root / 'fighter.def'
            def_path.write_text(
                '[Files]\n'
                'st1 = one.cns\n'
                'st = base.cns\n'
                'st0 = zero.cns\n'
                'stcommon = shared.cns\n'
                'cmd = commands.cmd\n'
                'anim = moves.air\n',
                encoding='utf-8',
            )
            expected = [
                str(root / 'base.cns'),
                str(root / 'zero.cns'),
                str(root / 'one.cns'),
                str(root / 'commands.cmd'),
            ]
            self.assertEqual(linter.discover_state_files_from_def(str(def_path)), expected)
            self.assertEqual(
                linter.discover_air_file_from_def(str(def_path)),
                str(root / 'moves.air'),
            )

    def test_run_cns_can_remove_tagged_lines_without_other_fixes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.cns'
            path.write_text('; [CNS Unknown Parameter] mystery = 1\n', encoding='utf-8')
            log, stats, _, _, wrote = linter.run_cns_file(
                str(path), str(path), False, False, False, False, False, False,
                'comment', False, do_remove_tagged_lines=True,
            )
            self.assertTrue(wrote)
            self.assertEqual(path.read_text(encoding='utf-8'), '')
            self.assertEqual(log, [])
            self.assertEqual(stats['tagged_lines_removed'], 1)
            totals = {
                'pruned': 0, 'duplicates_removed': 0, 'invalid_values_removed': 0,
                'headers_normalized': 0, 'cmd_pruned': 0,
                'cmd_duplicates_removed': 0, 'garbage_lines_handled': 0,
                'air_garbage_lines_handled': 0, 'tagged_lines_removed': 1,
            }
            summary = linter.render_batch_summary(
                totals=totals, has_cns=True, has_air=False, diffs_written=0,
                processed=1, failed=0, dry_run=False, multi=False, do_diff=False,
                removal_mode='comment',
            )
            self.assertTrue(any('Tagged lines removed:' in line and line.endswith('1')
                                for line in summary))
            self.assertEqual(summary[-1], '  All tasks ran successfully.')

            failed_summary = linter.render_batch_summary(
                totals=totals, has_cns=True, has_air=False, diffs_written=0,
                processed=0, failed=1, dry_run=False, multi=False, do_diff=False,
                removal_mode='comment',
            )
            self.assertEqual(failed_summary[-1], '  Some tasks failed; see errors above.')

    def test_commit_output_does_not_rewrite_unchanged_content(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.cns'
            path.write_text('clean\n', encoding='utf-8')
            source = linter.read_text_file(str(path))
            result = linter.commit_output(
                str(path), str(path), source, 'clean\n', True, True, False
            )
            self.assertEqual(result, (None, None, False))
            self.assertFalse((Path(str(path) + '.bak')).exists())



def run_cns(path, output=None, prune=True, backup=True):
    return linter.run_cns_file(
        str(path), str(output or path), prune, True, True, False, False, False,
        'comment', backup,
    )


class FileFidelityTests(unittest.TestCase):
    def test_non_utf8_bytes_line_endings_and_bom_survive(self):
        # Shift-JIS comment whose trail byte is 0x85 (a line break for splitlines).
        comment = b'; \x83L\x83\x85\x83\x89 comment'
        for bom in (b'', b'\xef\xbb\xbf'):
            with self.subTest(bom=bom), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / 'input.cns'
                # Flagged line ends in a kanji whose trail byte is 0xA0.
                original = (bom + comment + b'\r\n[Statedef 0]\r\ntype = S\r\n'
                            b'bogus = 1 \x88\xa0\r\n')
                path.write_bytes(original)
                log, stats, backup, _, wrote = run_cns(path)
                self.assertTrue(wrote)
                self.assertEqual(Path(backup).read_bytes(), original)
                self.assertEqual(path.read_bytes(), original.replace(b'bogus', b'; bogus'))
                report = linter.render_file_report(str(path), log, stats, wrote, backup,
                                                   None, False, str(path))
                '\n'.join(report).encode('utf-8')  # must not contain lone surrogates

    def test_missing_final_newline_is_not_a_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.cns'
            path.write_bytes(b'[Statedef 0]\ntype = S')
            self.assertFalse(run_cns(path)[4])
            path.write_bytes(b'[Statedef 0]\nbogus = 1')
            self.assertTrue(run_cns(path)[4])
            self.assertEqual(path.read_bytes(), b'[Statedef 0]\n; bogus = 1')

    def test_output_folder_equal_to_source_still_backs_up(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'input.cns'
            path.write_text('[Statedef 0]\nbogus = 1\n', encoding='utf-8')
            other_spelling = os.path.join(directory, '.', 'input.cns')  # pathlib would collapse '.'
            _, _, backup, _, wrote = run_cns(path, other_spelling)
            self.assertTrue(wrote)
            self.assertIsNotNone(backup)

    def test_output_paths_never_collide(self):
        inputs = [os.path.join('a', 'kfm', 'common.cmd'), os.path.join('b', 'kfm', 'common.cmd'),
                  os.path.join('c', 'ryu', 'common.cmd'), os.path.join('c', 'ryu', 'ryu.air')]
        planned = linter.plan_output_paths(inputs, 'out')
        self.assertEqual(len(set(planned.values())), 4)
        self.assertEqual(planned[inputs[3]], os.path.join('out', 'ryu.air'))
        self.assertEqual(planned[inputs[2]], os.path.join('out', 'ryu', 'common.cmd'))
        self.assertEqual(linter.plan_output_paths(inputs, None)[inputs[0]], inputs[0])

    def test_same_file_listed_twice_is_processed_once(self):
        paths = ['x.cns', os.path.join('.', 'x.cns'), 'y.cns']
        self.assertEqual(linter.dedupe_paths(paths), ['x.cns', 'y.cns'])


class BlockBoundaryTests(unittest.TestCase):
    def test_non_state_section_ends_state_block(self):
        content = (
            '[Statedef -1]\n\n[State -1, x]\ntype = ChangeState\nvalue = 200\n\n'
            '[Command]\nname = "QCF"\ncommand = ~D, DF, F\ntime = 15\n'
        )
        output, log, _ = linter.process_file(content, True, True, True, True, 'comment')
        self.assertEqual(log, [])
        self.assertEqual(output, content)

    def test_malformed_state_header_ends_block_and_stays(self):
        # MUGEN ends the block at any line starting with '[', so nothing may merge upward
        for header in ('[State 1, b', '[State 1, b] end', '[State 1, a;b]', '[State 1, "a;b"]',
                       '[State 1, a = b'):
            for mode in ('comment', 'tag', 'delete'):
                content = ('[Statedef 1]\n[State 1, a]\ntype = ChangeAnim\n'
                           'trigger1 = time = 0\nvalue = 1\n'
                           f'{header}\ntype = ChangeState\ntrigger1 = time = 9\n'
                           'value = 0\nctrl = 1\n')
                output, log, stats = linter.process_file(
                    content, True, True, True, True, mode, True)
                self.assertEqual(output, content, (header, mode))
                self.assertEqual(len(log), 1)
                self.assertIn('[CNS Malformed Header]', log[0])

    def test_valid_header_after_malformed_one_is_still_processed(self):
        output, _, stats = linter.process_file(
            '[Statedef 1]\n[State 1, a\ntype = Turn\n[State 9, b]\ntype = Turn\nbad = 1\n',
            True, True, True, True)
        self.assertIn('[State 1, a\n', output)
        self.assertIn('[State 1, b]\ntype = Turn\n; bad = 1\n', output)
        self.assertEqual(stats['pruned'], 1)

    def test_malformed_command_header_does_not_merge(self):
        content = '[Command]\nname = "a"\ncommand = x\n[Command\nname = "b"\ntime = 1\n'
        step1, _, _ = linter.process_file(content, True, True, True, True)
        output, log, _ = linter.process_cmd_file(step1, True, True)
        self.assertEqual(output, content)
        self.assertEqual(log, [])

    def test_malformed_action_header_does_not_hide_the_real_one(self):
        for before in ('', '[Begin Action 1]\n0,0,0,0,1\n'):
            content = before + '[Begin Action 5\n1,0,0,0,5\n[Begin Action 5]\n2,0,0,0,5\n'
            output, log, stats = linter.process_air_file(content, True, True, True, True)
            self.assertIn('[Begin Action 5\n', output)
            self.assertIn('\n[Begin Action 5]\n2,0,0,0,5\n', output)
            self.assertEqual(stats['duplicate_actions_removed'], 0)
            self.assertTrue(any('[AIR Malformed Header]' in entry for entry in log))


class EngineKeyTests(unittest.TestCase):
    def test_key_stops_at_first_blank(self):
        self.assertEqual(linter.engine_key('trigger1 time'), 'trigger1')
        self.assertEqual(linter.engine_key('trigger1\t!time'), 'trigger1')
        self.assertEqual(linter.engine_key('var (1)'), 'var (1)')
        self.assertIsNone(linter.engine_key(None))

    def test_known_key_with_extra_text_is_kept(self):
        # MUGEN reads the second trigger as 'trigger1 = 0'
        content = ('[Statedef 1]\n[State 1]\ntype = ChangeState\ntrigger1 = ctrl\n'
                   'trigger1 time = 0\nvalue = 0\n')
        output, log, _ = linter.process_file(content, True, True, True, True)
        self.assertEqual(output, content)
        self.assertEqual(log, [])

    def test_extra_text_still_prunes_and_dedupes_by_real_key(self):
        output, _, stats = linter.process_file(
            '[State 1]\ntype = CtrlSet\nvalue x = 1\nvalue = 2\nbad key = 3\n',
            True, True, False, True)
        self.assertIn('\nvalue x = 1\n; value = 2\n; bad key = 3\n', output)
        self.assertEqual((stats['pruned'], stats['duplicates_removed']), (1, 1))

    def test_cmd_known_key_with_extra_text_is_kept(self):
        content = '[Command]\nname = "a"\ncommand = x\ntime x = 1\n'
        output, _, _ = linter.process_cmd_file(content, True, True)
        self.assertEqual(output, content)

    def test_statetypeset_value_is_kept(self):
        content = '[State 1]\ntype = StateTypeSet\ntrigger1 = 1\nvalue = A\n'
        output, _, _ = linter.process_file(content, True, True, False, True)
        self.assertEqual(output, content)


class VarTargetTests(unittest.TestCase):
    def check(self, ctrl, body, removed):
        """Only the lines at the given positions of body may be commented out."""
        content = f'[State 1]\ntype = {ctrl}\ntrigger1 = 1\n'
        expected = content + ''.join(
            f'; {ln}\n' if n in removed else f'{ln}\n' for n, ln in enumerate(body))
        output, _, stats = linter.process_file(
            content + '\n'.join(body) + '\n', True, True, False, True)
        self.assertEqual(output, expected, (ctrl, body))
        self.assertEqual(stats['duplicates_removed'], len(removed))

    def test_with_value_v_wins_then_fv_in_any_order(self):
        for ctrl in ('VarSet', 'VarAdd', 'ParentVarSet', 'ParentVarAdd'):
            self.check(ctrl, ['var(1) = 5', 'v = 2', 'value = 3'], {0})
            self.check(ctrl, ['fv = 1', 'v = 2', 'value = 3'], {0})
            self.check(ctrl, ['fvar(1) = 5', 'value = 3', 'fv = 2', 'fv = 4'], {0, 3})

    def test_without_value_first_var_line_wins(self):
        for ctrl in ('VarSet', 'VarAdd', 'ParentVarSet', 'ParentVarAdd'):
            self.check(ctrl, ['v = 2', 'var(1) = 5', 'fvar(3) = 1'], {0, 2})
        self.check('VarSet', ['sysvar(1) = 5', 'var(1) = 5'], {1})
        self.check('ParentVarSet', ['sysvar(1) = 5', 'var(1) = 5'], {0})

    def test_left_alone_when_engine_uses_no_target(self):
        self.check('VarSet', ['var(1) = 5', 'var(2) = 5', 'value = 3'], set())
        self.check('VarSet', ['v = 1', 'fv = 2'], set())


class CliTests(unittest.TestCase):
    def test_prompts_take_default_without_console(self):
        with mock.patch('builtins.input', side_effect=EOFError), \
                mock.patch('builtins.print'):
            self.assertTrue(linter.ask_yes_no('?', default=True))
            self.assertFalse(linter.ask_yes_no('?', default=False))
            self.assertEqual(linter.ask_choice('?', {'a': 'A', 'b': 'B'}, 'b'), 'b')

    def test_unreadable_def_is_reported_not_raised(self):
        with mock.patch('builtins.print'):
            files, _, failed = linter.expand_inputs(['does-not-exist.def'])
        self.assertEqual((files, failed), ([], 1))


if __name__ == '__main__':
    unittest.main()
