#!/usr/bin/env python3
"""Network.dll 0x6C7 plaintext serializer: R15 synthetic grammar reference.

Covers all 65 previously indexed top-level sites, all 5 primitive variable
arrays and all 14 indexed nested child layouts. Uses fail-closed count and
wire-length checks. This is a STATIC-INFERRED reference implementation:
NEITHER real 509 plaintext nor a playable/encrypted SAV has been validated.
"""
from __future__ import annotations
import csv
from pathlib import Path
from r15_child_grammars import NEW_CHILD, SPECS, encode_new, decode_new, expected_new_length

RECORD_SIZE = 0x6986
# Verified primitive array layouts in 0x180071E90 and matching estimator.
# Map count byte offset => (data start, item width, stride); 0x25E is byte span.
PRIMITIVES = {
 0x25e:(0x25f,1,1),
 0x2c4:(0x2c5,2,2),
 0x2d9:(0x2da,2,2),
 0x3e9:(0x3ea,2,2),
 0x119d:(0x119e,4,4),
}

FIELDS=[{'offset': '0x0', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f25d', 'reader_helper': '0x1800277f0', 'source_va': '0x180071edb', 'source_instruction': 'mov    edx,DWORD PTR [rdi]', 'write_va': '0x180071ee5', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '3', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x4', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f27e', 'reader_helper': '0x1800277f0', 'source_va': '0x180071ef1', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x4]', 'write_va': '0x180071ef4', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x8', 'byte_width': '32', 'type': 'byte_span', 'reader_va': '0x18006f2a5', 'reader_helper': '0x180027840', 'source_va': '0x180071efc', 'source_instruction': 'lea    rdx,[rdi+0x8]', 'write_va': '0x180071f0a', 'write_helper_va': '0x180027970', 'source_form': 'span_pointer', 'instruction_gap': '3', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x28', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f2c6', 'reader_helper': '0x1800277f0', 'source_va': '0x180071f16', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x28]', 'write_va': '0x180071f19', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x2c', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f2e7', 'reader_helper': '0x1800277f0', 'source_va': '0x180071f25', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x2c]', 'write_va': '0x180071f28', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x30', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f308', 'reader_helper': '0x180027790', 'source_va': '0x180071f34', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x30]', 'write_va': '0x180071f38', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x31', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f332', 'reader_helper': '0x1800277f0', 'source_va': '0x180071f40', 'source_instruction': 'lea    r15,[rdi+0x31]', 'write_va': '0x180071f57', 'write_helper_va': '0x180027930', 'source_form': 'loop_base_or_indirect', 'instruction_gap': '5', 'confidence': 'verified_loop_base_only'}, {'offset': '0x49', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x18006f35e', 'reader_helper': '0x1800278a0', 'source_va': '0x180071f69', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x49]', 'write_va': '0x180071f71', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x4b', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f380', 'reader_helper': '0x1800277f0', 'source_va': '0x180071f7d', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x4b]', 'write_va': '0x180071f80', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x4f', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f3a2', 'reader_helper': '0x1800277f0', 'source_va': '0x180071f8c', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x4f]', 'write_va': '0x180071f8f', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x53', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f3c7', 'reader_helper': '0x180027790', 'source_va': '0x180071f97', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x53]', 'write_va': '0x180071faa', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0xdb', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f448', 'reader_helper': '0x180027790', 'source_va': '0x180072002', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0xdb]', 'write_va': '0x18007201b', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x232', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f4c8', 'reader_helper': '0x180027790', 'source_va': '0x180072088', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x232]', 'write_va': '0x180072093', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x233', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f4f0', 'reader_helper': '0x180027790', 'source_va': '0x18007209b', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x233]', 'write_va': '0x1800720b4', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x25c', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f566', 'reader_helper': '0x180027790', 'source_va': '0x180072114', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x25c]', 'write_va': '0x18007211f', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x25d', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f58b', 'reader_helper': '0x180027790', 'source_va': '0x18007212b', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x25d]', 'write_va': '0x180072132', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x25e', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f5b3', 'reader_helper': '0x180027790', 'source_va': '0x18007213a', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x25e]', 'write_va': '0x180072153', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x25f', 'byte_width': '', 'type': 'byte_span', 'reader_va': '0x18006f5ea', 'reader_helper': '0x180027840', 'source_va': '0x18007216a', 'source_instruction': 'lea    rdx,[rdi+0x25f]', 'write_va': '0x180072175', 'write_helper_va': '0x180027970', 'source_form': 'span_pointer', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x2c3', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f60f', 'reader_helper': '0x180027790', 'source_va': '0x18007217d', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x2c3]', 'write_va': '0x180072188', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x2c4', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f637', 'reader_helper': '0x180027790', 'source_va': '0x180072190', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x2c4]', 'write_va': '0x1800721a9', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x2d9', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f6ad', 'reader_helper': '0x180027790', 'source_va': '0x1800721f3', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x2d9]', 'write_va': '0x18007220c', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x2ee', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f71c', 'reader_helper': '0x180027790', 'source_va': '0x180072253', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x2ee]', 'write_va': '0x18007226c', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3d5', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f798', 'reader_helper': '0x180027790', 'source_va': '0x1800722d8', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x3d5]', 'write_va': '0x1800722e3', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3d6', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x18006f7bd', 'reader_helper': '0x1800278a0', 'source_va': '0x1800722ef', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x3d6]', 'write_va': '0x1800722f6', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3d8', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f7e2', 'reader_helper': '0x1800277f0', 'source_va': '0x180072302', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x3d8]', 'write_va': '0x180072308', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3dc', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f807', 'reader_helper': '0x1800277f0', 'source_va': '0x180072314', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x3dc]', 'write_va': '0x18007231a', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3e0', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f82c', 'reader_helper': '0x1800277f0', 'source_va': '0x180072326', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x3e0]', 'write_va': '0x18007232c', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3e4', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f851', 'reader_helper': '0x180027790', 'source_va': '0x180072338', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x3e4]', 'write_va': '0x18007233f', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3e5', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006f876', 'reader_helper': '0x1800277f0', 'source_va': '0x18007234b', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x3e5]', 'write_va': '0x180072351', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3e9', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f89e', 'reader_helper': '0x180027790', 'source_va': '0x180072359', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x3e9]', 'write_va': '0x180072372', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3f4', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f909', 'reader_helper': '0x180027790', 'source_va': '0x1800723b3', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x3f4]', 'write_va': '0x1800723be', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x3f5', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f931', 'reader_helper': '0x180027790', 'source_va': '0x1800723c6', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x3f5]', 'write_va': '0x1800723df', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x412', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006f9bb', 'reader_helper': '0x180027790', 'source_va': '0x180072448', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x412]', 'write_va': '0x180072461', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x42f', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006fa38', 'reader_helper': '0x1800277f0', 'source_va': '0x1800724c8', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x42f]', 'write_va': '0x1800724d2', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x433', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fa5d', 'reader_helper': '0x180027790', 'source_va': '0x1800724de', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x433]', 'write_va': '0x1800724e5', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x434', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006fa82', 'reader_helper': '0x1800277f0', 'source_va': '0x1800724f1', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x434]', 'write_va': '0x1800724f7', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x438', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006faa7', 'reader_helper': '0x1800277f0', 'source_va': '0x180072503', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x438]', 'write_va': '0x180072509', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x43c', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006facc', 'reader_helper': '0x1800277f0', 'source_va': '0x180072515', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x43c]', 'write_va': '0x18007251b', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x440', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006faf4', 'reader_helper': '0x180027790', 'source_va': '0x180072523', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x440]', 'write_va': '0x18007253c', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x119d', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fb7e', 'reader_helper': '0x180027790', 'source_va': '0x1800725ab', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x119d]', 'write_va': '0x1800725c4', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x11b6', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fbed', 'reader_helper': '0x180027790', 'source_va': '0x180072602', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x11b6]', 'write_va': '0x18007261b', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x1234', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006fc68', 'reader_helper': '0x1800277f0', 'source_va': '0x180072688', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x1234]', 'write_va': '0x180072692', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x1238', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fc90', 'reader_helper': '0x180027790', 'source_va': '0x18007269a', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x1238]', 'write_va': '0x1800726b3', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x4399', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fd10', 'reader_helper': '0x180027790', 'source_va': '0x18007271b', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x4399]', 'write_va': '0x180072734', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x448a', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006fda4', 'reader_helper': '0x1800277f0', 'source_va': '0x18007279c', 'source_instruction': 'lea    r15,[rdi+0x448a]', 'write_va': '0x1800727b7', 'write_helper_va': '0x180027930', 'source_form': 'loop_base_or_indirect', 'instruction_gap': '5', 'confidence': 'verified_loop_base_only'}, {'offset': '0x44da', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fdd6', 'reader_helper': '0x180027790', 'source_va': '0x1800727c9', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x44da]', 'write_va': '0x1800727e2', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x4709', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fe5b', 'reader_helper': '0x180027790', 'source_va': '0x180072848', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x4709]', 'write_va': '0x180072861', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x68a7', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006fede', 'reader_helper': '0x180027790', 'source_va': '0x1800728cb', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x68a7]', 'write_va': '0x1800728e4', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6944', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x18006ff5b', 'reader_helper': '0x180027790', 'source_va': '0x18007294b', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x6944]', 'write_va': '0x180072956', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6945', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006ff80', 'reader_helper': '0x1800277f0', 'source_va': '0x180072962', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x6945]', 'write_va': '0x180072968', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6949', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006ffa5', 'reader_helper': '0x1800277f0', 'source_va': '0x180072974', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x6949]', 'write_va': '0x18007297a', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x694d', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006ffca', 'reader_helper': '0x1800277f0', 'source_va': '0x180072986', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x694d]', 'write_va': '0x18007298c', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6951', 'byte_width': '4', 'type': 'u32_be', 'reader_va': '0x18006ffef', 'reader_helper': '0x1800277f0', 'source_va': '0x180072998', 'source_instruction': 'mov    edx,DWORD PTR [rdi+0x6951]', 'write_va': '0x18007299e', 'write_helper_va': '0x180027930', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6955', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x180070014', 'reader_helper': '0x180027790', 'source_va': '0x1800729aa', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x6955]', 'write_va': '0x1800729b1', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6956', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x180070039', 'reader_helper': '0x1800278a0', 'source_va': '0x1800729bd', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x6956]', 'write_va': '0x1800729c4', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6958', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x180070061', 'reader_helper': '0x180027790', 'source_va': '0x1800729cc', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x6958]', 'write_va': '0x1800729e5', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '6', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6977', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x1800700da', 'reader_helper': '0x1800278a0', 'source_va': '0x180072a48', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x6977]', 'write_va': '0x180072a53', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '2', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6979', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x1800700ff', 'reader_helper': '0x1800278a0', 'source_va': '0x180072a5f', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x6979]', 'write_va': '0x180072a66', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x697b', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x180070124', 'reader_helper': '0x180027790', 'source_va': '0x180072a72', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x697b]', 'write_va': '0x180072a79', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x697c', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x180070149', 'reader_helper': '0x180027790', 'source_va': '0x180072a85', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x697c]', 'write_va': '0x180072a8c', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x697d', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x18007016e', 'reader_helper': '0x1800278a0', 'source_va': '0x180072a98', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x697d]', 'write_va': '0x180072a9f', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x697f', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x180070193', 'reader_helper': '0x1800278a0', 'source_va': '0x180072aab', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x697f]', 'write_va': '0x180072ab2', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6981', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x1800701b8', 'reader_helper': '0x1800278a0', 'source_va': '0x180072abe', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x6981]', 'write_va': '0x180072ac5', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6983', 'byte_width': '1', 'type': 'u8', 'reader_va': '0x1800701dd', 'reader_helper': '0x180027790', 'source_va': '0x180072ad1', 'source_instruction': 'movzx  edx,BYTE PTR [rdi+0x6983]', 'write_va': '0x180072ad8', 'write_helper_va': '0x1800278f0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}, {'offset': '0x6984', 'byte_width': '2', 'type': 'u16_be', 'reader_va': '0x180070202', 'reader_helper': '0x1800278a0', 'source_va': '0x180072ae4', 'source_instruction': 'movzx  edx,WORD PTR [rdi+0x6984]', 'write_va': '0x180072aeb', 'write_helper_va': '0x1800279d0', 'source_form': 'scalar', 'instruction_gap': '1', 'confidence': 'verified_direct_source_to_helper'}]
BOUNDS={83: 5, 219: 6, 563: 10, 606: 100, 708: 10, 729: 10, 750: 5, 1001: 5, 1013: 1, 1042: 1, 1088: 6, 4509: 6, 4534: 5, 4664: 20, 17305: 5, 17626: 6, 18185: 1, 26791: 1, 26968: 6}
NESTED_OFFSETS=frozenset(BOUNDS)-frozenset(PRIMITIVES)
# Original four small self-contained nested child writers, independently verified against
# their own Network.dll instructions. Remaining child grammars rejected when added to this specific build.
SUPPORTED_CHILD=frozenset((0x53,0x233,0x2ee,0x6958)) | frozenset(NEW_CHILD)
UNSUPPORTED_NESTED=NESTED_OFFSETS-SUPPORTED_CHILD
assert len(NESTED_OFFSETS)==14 and len(SUPPORTED_CHILD)==14

def _child_spec(record, count_off, start):
    """Encode one native child entry to its *own* length-prefixed wire record."""
    if count_off==0x53:
        n=record[start+6]
        if n>10:raise ValueError('0x53 child count exceeds 10')
        body=bytearray(record[start:start+1])
        body.extend(int.from_bytes(record[start+1:start+5],'little').to_bytes(4,'big'))
        body.extend(record[start+5:start+7])
        for i in range(n):
            at=start+7+2*i
            body.extend(int.from_bytes(record[at:at+2],'little').to_bytes(2,'big'))
    elif count_off==0x233:
        body=bytearray()
        for off in (0,2):
            body.extend(int.from_bytes(record[start+off:start+off+2],'little').to_bytes(2,'big'))
    elif count_off==0x2ee:
        n=record[start]
        if n>10:raise ValueError('0x2EE child count exceeds 10')
        body=bytearray([n])
        for i in range(n):
            at=start+1+4*i
            body.extend(int.from_bytes(record[at:at+4],'little').to_bytes(4,'big'))
        body.extend(record[start+0x29:start+0x2a])
        body.extend(int.from_bytes(record[start+0x2a:start+0x2e],'little').to_bytes(4,'big'))
    elif count_off==0x6958:
        body=bytearray(int.from_bytes(record[start:start+4],'little').to_bytes(4,'big'))
        body.extend(record[start+4:start+5])
    else:raise UnsupportedNestedCount(hex(count_off))
    length=2+len(body)
    return length.to_bytes(2,'big')+body

def _decode_child(wire, pos, record, count_off, start):
    if pos+2>len(wire):raise ValueError('Truncated child header')
    expected=int.from_bytes(wire[pos:pos+2],'big')
    if expected<2 or pos+expected>len(wire):raise ValueError('Bad child length')
    piece=wire[pos+2:pos+expected]
    if count_off==0x53:
        if len(piece)<7 or piece[6]>10 or len(piece)!=7+2*piece[6]:
            raise ValueError('Invalid 0x53 child')
        record[start]=piece[0]
        record[start+1:start+5]=int.from_bytes(piece[1:5],'big').to_bytes(4,'little')
        record[start+5:start+7]=piece[5:7]
        for i in range(piece[6]):
            at=start+7+i*2
            record[at:at+2]=int.from_bytes(piece[7+i*2:9+i*2],'big').to_bytes(2,'little')
    elif count_off==0x233:
        if len(piece)!=4:raise ValueError('Invalid 0x233 child')
        for i in range(2):
            record[start+2*i:start+2*i+2]=int.from_bytes(piece[2*i:2*i+2],'big').to_bytes(2,'little')
    elif count_off==0x2ee:
        if len(piece)<6 or piece[0]>10 or len(piece)!=6+4*piece[0]:
            raise ValueError('Invalid 0x2EE child')
        n=piece[0];record[start]=n
        for i in range(n):
            at=start+1+4*i
            record[at:at+4]=int.from_bytes(piece[1+4*i:5+4*i],'big').to_bytes(4,'little')
        record[start+0x29]=piece[1+4*n]
        record[start+0x2a:start+0x2e]=int.from_bytes(piece[2+4*n:6+4*n],'big').to_bytes(4,'little')
    elif count_off==0x6958:
        if len(piece)!=5:raise ValueError('Invalid 0x6958 child')
        record[start:start+4]=int.from_bytes(piece[:4],'big').to_bytes(4,'little')
        record[start+4]=piece[4]
    else:raise UnsupportedNestedCount(hex(count_off))
    return pos+expected


class UnsupportedNestedCount(ValueError):
 """A nonzero nested object count is not yet covered by the subset grammar."""

def _ensure(record:bytes|bytearray|memoryview):
 if len(record)!=RECORD_SIZE: raise ValueError('Expected exactly 0x6986 bytes of native state')


def _encode_items(record:bytes|bytearray|memoryview)->bytes:
 _ensure(record)
 out=bytearray()
 for f in FIELDS:
  off=int(f['offset'],16);kind=f['source_form']
  if kind=='scalar':
   width=int(f['byte_width']);val=int.from_bytes(record[off:off+width],'little')
   if off in BOUNDS:
    if val>BOUNDS[off]:raise ValueError(f'Count {hex(off)} exceeds {BOUNDS[off]}')
    if off in UNSUPPORTED_NESTED and val:
     raise UnsupportedNestedCount(f'Nonzero nested count at {hex(off)} requires a child codec')
   out.extend(val.to_bytes(width,'big'))
   if off in PRIMITIVES:
    start,item_width,stride=PRIMITIVES[off]
    for i in range(val):
     addr=start+i*stride
     if addr+item_width>RECORD_SIZE:raise ValueError('array runs beyond state memory')
     v=int.from_bytes(record[addr:addr+item_width],'little')
     out.extend(v.to_bytes(item_width,'big'))
   if off in SUPPORTED_CHILD:
    for i in range(val):
     if off in NEW_CHILD:
      start,stride=SPECS[off]
      out.extend(encode_new(record,off,start+i*stride))
     else:
      start,stride={0x53:(0x54,0x1b),0x233:(0x234,4),0x2ee:(0x2ef,0x2e),0x6958:(0x6959,5)}[off]
      out.extend(_child_spec(record,off,start+i*stride))
  elif kind=='span_pointer':
   if off==0x8:out.extend(record[off:off+32])
   elif off==0x25f:
    # Bytes for 0x25E are already emitted immediately after its count.
    pass
   else:raise AssertionError('Unknown span')
  elif kind=='loop_base_or_indirect':
   repeats={0x31:6,0x448a:20}[off]
   for i in range(repeats):
    at=off+i*4
    out.extend(int.from_bytes(record[at:at+4],'little').to_bytes(4,'big'))
  else:raise AssertionError(f'Unhandled {kind}')
 return bytes(out)


def encode_plain(record:bytes|bytearray|memoryview)->bytes:
 """Return 2-byte BE total length + serialized top-level state.

 This does NOT produce a complete full-state grammar when nested counts are set.
 The caller must not interpret successful zero-nested serialization as a game-valid state.
 """
 body=_encode_items(record)
 total=len(body)+2
 if total>0xffff:raise ValueError('Native length header would overflow u16')
 return total.to_bytes(2,'big')+body


def decode_plain(wire:bytes|bytearray|memoryview)->bytes:
 """Decode only grammar supported by encode_plain; reject trailing/truncated bytes."""
 if len(wire)<2:raise ValueError('Missing 2-byte plain length')
 declared=int.from_bytes(wire[:2],'big')
 if declared!=len(wire):raise ValueError('Plain length mismatch')
 record=bytearray(RECORD_SIZE)
 pos=2
 def take(n):
  nonlocal pos
  if pos+n>len(wire):raise ValueError('Truncated plain body')
  b=wire[pos:pos+n];pos+=n;return b
 for f in FIELDS:
  off=int(f['offset'],16);kind=f['source_form']
  if kind=='scalar':
   width=int(f['byte_width']);raw=take(width)
   v=int.from_bytes(raw,'big');record[off:off+width]=v.to_bytes(width,'little')
   if off in BOUNDS:
    if v>BOUNDS[off]:raise ValueError(f'Count {hex(off)} exceeds {BOUNDS[off]}')
    if off in UNSUPPORTED_NESTED and v:
     raise UnsupportedNestedCount(f'Nonzero nested count at {hex(off)} requires a child codec')
   if off in PRIMITIVES:
    start,item_width,stride=PRIMITIVES[off]
    for i in range(v):
     raw=take(item_width)
     addr=start+i*stride
     record[addr:addr+item_width]=int.from_bytes(raw,'big').to_bytes(item_width,'little')
   if off in SUPPORTED_CHILD:
    if off in NEW_CHILD:
     start,stride=SPECS[off]
     for i in range(v):pos=decode_new(wire,pos,record,off,start+i*stride)
    else:
     start,stride={0x53:(0x54,0x1b),0x233:(0x234,4),0x2ee:(0x2ef,0x2e),0x6958:(0x6959,5)}[off]
     for i in range(v):pos=_decode_child(wire,pos,record,off,start+i*stride)
  elif kind=='span_pointer':
   if off==0x8:record[off:off+32]=take(32)
   elif off==0x25f:pass
   else:raise AssertionError('Unknown span')
  elif kind=='loop_base_or_indirect':
   for i in range({0x31:6,0x448a:20}[off]):
    raw=take(4)
    at=off+4*i
    record[at:at+4]=int.from_bytes(raw,'big').to_bytes(4,'little')
  else:raise AssertionError(f'Unhandled {kind}')
 if pos!=len(wire):raise ValueError(f'Trailing bytes: {len(wire)-pos}')
 return bytes(record)


def predict_plain_length(record:bytes|bytearray|memoryview)->int:
 """Predicts emitted plaintext length from independently transcribed layouts.

 Starts at 265-byte all-zero baseline. Native estimator conventions omit some
 nested length headers; THIS predicts actual reference writer output bytes.
 """
 _ensure(record)
 for off,max_count in BOUNDS.items():
  count=record[off]
  if count>max_count:raise ValueError(f'Count {hex(off)} exceeds {max_count}')
  if off in UNSUPPORTED_NESTED and count:raise UnsupportedNestedCount(hex(off))
 base=2+263+sum(record[off]*kind[1] for off,kind in PRIMITIVES.items())
 for off in SUPPORTED_CHILD:
  if off in NEW_CHILD:
   start,stride=SPECS[off]
   for i in range(record[off]):base+=expected_new_length(record,off,start+i*stride)
  else:
   start,stride={0x53:(0x54,0x1b),0x233:(0x234,4),0x2ee:(0x2ef,0x2e),0x6958:(0x6959,5)}[off]
   for i in range(record[off]):base+=len(_child_spec(record,off,start+i*stride))
 return base
