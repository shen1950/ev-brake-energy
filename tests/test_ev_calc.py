#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ev-brake-energy 回归测试（标准库 unittest）。

运行方式（在项目根目录）：
    py -3 -m unittest discover -s tests -p "test_*.py" -v

测试覆盖：
- brake-system 手算校核（制动力分配、I 曲线、同步附着系数、制动器压力/踏板、
  单次制动能量与温升、回馈边界与能量上限关系）
- lap-energy 手算校核（简单恒速 / 匀加速工况逐段能耗、匀减速回馈、功率限值裁剪）
- 边界与非法输入（中文错误与非 0 退出码）
- JSON 结构、文件输出、--quiet、--help、退出码
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ev_calc.py"
sys.path.insert(0, str(SCRIPT.parent))
import ev_calc  # noqa: E402


def brake_result(*args: str) -> dict:
    ns = ev_calc.build_parser().parse_args(["brake-system", "--quiet", *args])
    return ev_calc.compute_brake_system(ns)


def lap_result(*args: str) -> dict:
    ns = ev_calc.build_parser().parse_args(["lap-energy", "--quiet", *args])
    return ev_calc.compute_lap_energy(ns)


def run_cli(*args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=90,
    )


@contextmanager
def temp_csv(content: str, name: str = "cycle.csv"):
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / name
        p.write_text(content, encoding="utf-8")
        yield str(p)


class TestBrakeHandCalc(unittest.TestCase):
    """brake-system 典型算例手算校核（默认示例参数）。"""

    @classmethod
    def setUpClass(cls):
        cls.res = brake_result()
        cls.inputs = cls.res["inputs"]
        cls.r = cls.res["results"]

    def test_schema_and_sections(self):
        self.assertEqual(self.res["schema"], "ev-brake-energy/brake-system/v1")
        self.assertEqual(self.res["subcommand"], "brake-system")
        for key in ("operating_point", "distribution", "brake_hardware", "thermal", "regen"):
            self.assertIn(key, self.r)
        for key in ("warnings", "assumptions", "not_evaluated", "disclaimer"):
            self.assertIn(key, self.res)

    def test_defaults_echo_and_parameter_note(self):
        names = [d["parameter"] for d in self.res["defaults_used"]]
        self.assertIn("mass", names)
        self.assertIn("deceleration_mps2", names)
        self.assertIn("regen_efficiency", names)
        self.assertEqual(self.res["defaults_used"][0]["value"], 1500.0)
        self.assertIn("示例值", self.res["defaults_used"][0]["note"])
        self.assertIn("实车", self.res["defaults_used"][0]["note"])
        self.assertIn("确认", self.res["defaults_used"][0]["note"])
        self.assertIn("示例值", self.res["parameter_note"])
        self.assertIn("实车", self.res["parameter_note"])
        self.assertIn("论文", self.res["parameter_note"])
        self.assertEqual(self.res["input_sources"]["mass_kg"], "default_example")
        self.assertEqual(self.res["input_sources"]["braking_intensity_z"], "derived_from_decel")

    def test_explicit_param_not_in_defaults(self):
        res = brake_result("--mass", "1600", "--z", "0.5")
        names = [d["parameter"] for d in res["defaults_used"]]
        self.assertNotIn("mass", names)
        self.assertEqual(res["inputs"]["mass_kg"], 1600.0)
        self.assertEqual(res["input_sources"]["mass_kg"], "user")
        self.assertAlmostEqual(res["inputs"]["deceleration_mps2"], 0.5 * 9.81, places=9)
        self.assertAlmostEqual(res["inputs"]["braking_intensity_z"], 0.5, places=12)
        self.assertEqual(res["input_sources"]["braking_intensity_z"], "user")
        self.assertEqual(res["input_sources"]["deceleration_mps2"], "derived_from_z")

    def test_hand_calculated_distribution(self):
        # 手算：β = Af·Ref / (Af·Ref + Ar·Rer)
        # Af=25, Ar=14 cm²；Df=280, Dr=240, h_pad=45 → Ref=117.5 mm, Rer=97.5 mm
        beta = (25 * 117.5) / (25 * 117.5 + 14 * 97.5)
        dist = self.r["distribution"]
        self.assertAlmostEqual(dist["beta_from_hardware"], beta, places=10)
        self.assertAlmostEqual(dist["beta_used"], beta, places=10)
        self.assertEqual(dist["beta_source"], "hardware_derived")
        # w_f=0.56, w_r=0.44, k=h/L=0.5/2.7, z=6.5/9.81
        z = 6.5 / 9.81
        k = 0.5 / 2.7
        self.assertAlmostEqual(dist["cg_height_to_wheelbase"], k, places=12)
        self.assertAlmostEqual(dist["synchronous_adhesion_coeff"], (beta - 0.56) / k, places=10)
        self.assertAlmostEqual(dist["synchronous_adhesion_coeff"], 0.6628099942, places=9)
        f_total = 1500.0 * 6.5
        self.assertAlmostEqual(self.r["operating_point"]["total_brake_force_N"], f_total, places=9)
        self.assertAlmostEqual(dist["ideal_front_force_N"], f_total * (0.56 + k * z), places=6)
        self.assertAlmostEqual(dist["ideal_rear_force_N"], f_total * (0.44 - k * z), places=6)
        self.assertAlmostEqual(dist["actual_front_force_N"], beta * f_total, places=6)
        self.assertAlmostEqual(dist["actual_rear_force_N"], (1 - beta) * f_total, places=6)
        n_f = 1500.0 * 9.81 * (0.56 + k * z)
        n_r = 1500.0 * 9.81 * (0.44 - k * z)
        self.assertAlmostEqual(self.r["operating_point"]["front_normal_load_N"], n_f, places=6)
        self.assertAlmostEqual(self.r["operating_point"]["rear_normal_load_N"], n_r, places=6)
        self.assertAlmostEqual(dist["front_adhesion_utilization"], beta * f_total / n_f, places=9)
        self.assertAlmostEqual(dist["rear_adhesion_utilization"], (1 - beta) * f_total / n_r, places=9)

    def test_i_curve_samples(self):
        curve = self.r["distribution"]["ideal_I_curve"]
        self.assertEqual(len(curve), 10)
        self.assertAlmostEqual(curve[0]["z"], 0.1)
        self.assertAlmostEqual(curve[6]["z"], 0.7)
        # z=0.7: 理想前轴占比 = 0.56 + k*0.7
        k = 0.5 / 2.7
        self.assertAlmostEqual(curve[6]["ideal_front_ratio"], 0.56 + k * 0.7, places=12)
        f_total = 1500.0 * 9.81 * 0.7
        self.assertAlmostEqual(curve[6]["ideal_front_force_N"], f_total * (0.56 + k * 0.7), places=6)
        self.assertAlmostEqual(curve[6]["actual_front_force_N"], self.r["distribution"]["beta_used"] * f_total, places=6)

    def test_lock_order_and_adhesion_limit(self):
        dist = self.r["distribution"]
        beta = dist["beta_used"]
        mu = 0.90
        k = 0.5 / 2.7
        z_f = mu * 0.56 / (beta - mu * k)
        z_r = mu * 0.44 / ((1 - beta) + mu * k)
        self.assertAlmostEqual(dist["front_lock_z"], z_f, places=10)
        self.assertAlmostEqual(dist["rear_lock_z"], z_r, places=10)
        self.assertEqual(dist["first_lock_axle"], "rear")
        self.assertAlmostEqual(z_r, 0.8183101861, places=9)
        self.assertAlmostEqual(dist["adhesion_limited_braking_intensity"], z_r, places=10)
        self.assertAlmostEqual(dist["adhesion_limited_decel_mps2"], z_r * 9.81, places=8)
        self.assertEqual(self.res["warnings"], [])

    def test_user_beta_override(self):
        res = brake_result("--brake-force-split", "0.70")
        dist = res["results"]["distribution"]
        self.assertEqual(dist["beta_source"], "user")
        self.assertAlmostEqual(dist["beta_used"], 0.70, places=12)
        self.assertAlmostEqual(dist["synchronous_adhesion_coeff"], (0.70 - 0.56) / (0.5 / 2.7), places=9)
        self.assertAlmostEqual(dist["actual_front_force_N"], 0.70 * 9750.0, places=6)
        # 与硬件推导 β≈0.6827 不一致 → 应有提示与压力差警告
        self.assertTrue(any("不一致" in w for w in res["warnings"]))
        self.assertTrue(any("管路压力" in w for w in res["warnings"]))
        self.assertGreater(res["results"]["brake_hardware"]["pressure_mismatch_MPa"], 0.0)

    def test_hand_calculated_brake_hardware(self):
        hw = self.r["brake_hardware"]
        beta = self.r["distribution"]["beta_used"]
        f_total = 9750.0
        r_w = 0.32
        r_eff_f = (280 / 2 - 45 / 2) / 1000.0
        r_eff_r = (240 / 2 - 45 / 2) / 1000.0
        t_fw = beta * f_total / 2 * r_w
        t_rw = (1 - beta) * f_total / 2 * r_w
        self.assertAlmostEqual(hw["front_effective_radius_m"], r_eff_f, places=12)
        self.assertAlmostEqual(hw["rear_effective_radius_m"], r_eff_r, places=12)
        self.assertAlmostEqual(hw["front_wheel_torque_Nm"], t_fw, places=6)
        self.assertAlmostEqual(hw["rear_wheel_torque_Nm"], t_rw, places=6)
        p_f = t_fw / (2 * 0.38 * 25e-4 * r_eff_f) / 1e6
        p_r = t_rw / (2 * 0.38 * 14e-4 * r_eff_r) / 1e6
        self.assertAlmostEqual(hw["front_line_pressure_MPa"], p_f, places=8)
        self.assertAlmostEqual(hw["rear_line_pressure_MPa"], p_r, places=8)
        self.assertAlmostEqual(p_f, 4.7707880975, places=7)
        self.assertAlmostEqual(hw["front_line_pressure_MPa"], hw["rear_line_pressure_MPa"], places=8)
        a_mc = math.pi * 22.0 ** 2 / 4
        pedal = p_f * 1e6 * (a_mc * 1e-6) / (4.0 * 0.85)
        self.assertAlmostEqual(hw["master_cylinder_area_mm2"], a_mc, places=9)
        self.assertAlmostEqual(hw["pedal_force_N"], pedal, places=6)
        self.assertAlmostEqual(hw["pedal_force_N"], 533.39194515, places=5)
        # 液容积：每个卡钳两侧 2*A_p*s_clear，每轴 2 个卡钳 → 4*A_p*s_clear
        v_front = 4 * 2500 * 0.15 / 1000.0
        v_rear = 4 * 1400 * 0.15 / 1000.0
        v_total = v_front + v_rear + 1.0
        self.assertAlmostEqual(hw["fluid_volume_ml"]["front_axle_ml"], v_front, places=9)
        self.assertAlmostEqual(hw["fluid_volume_ml"]["rear_axle_ml"], v_rear, places=9)
        self.assertAlmostEqual(hw["fluid_volume_ml"]["total_ml"], v_total, places=9)
        stroke = v_total * 1000 / a_mc
        self.assertAlmostEqual(hw["master_cylinder_stroke_mm"], stroke, places=6)
        self.assertAlmostEqual(hw["pedal_travel_mm"], 4 * stroke, places=6)

    def test_hand_calculated_thermal(self):
        th = self.r["thermal"]
        beta = self.r["distribution"]["beta_used"]
        v0 = 100.0 / 3.6
        e_kin = 0.5 * 1500.0 * v0 * v0
        self.assertAlmostEqual(th["kinetic_energy_J"], e_kin, places=6)
        self.assertAlmostEqual(th["kinetic_energy_Wh"], e_kin / 3600.0, places=9)
        mf = 7200 * math.pi * (0.14 ** 2 - 0.095 ** 2) * 0.028
        mr = 7200 * math.pi * (0.12 ** 2 - 0.075 ** 2) * 0.022
        self.assertAlmostEqual(th["front_disc_mass_kg"], mf, places=9)
        self.assertAlmostEqual(th["rear_disc_mass_kg"], mr, places=9)
        pure = th["pure_friction"]
        self.assertAlmostEqual(pure["per_front_disc_J"], beta * e_kin / 2, places=6)
        self.assertAlmostEqual(pure["per_rear_disc_J"], (1 - beta) * e_kin / 2, places=6)
        dt_f = (beta * e_kin / 2) / (mf * 500.0)
        dt_r = ((1 - beta) * e_kin / 2) / (mr * 500.0)
        self.assertAlmostEqual(pure["front_disc_temp_rise_K"], dt_f, places=9)
        self.assertAlmostEqual(pure["rear_disc_temp_rise_K"], dt_r, places=9)
        self.assertAlmostEqual(pure["front_disc_final_temp_c"], 25.0 + dt_f, places=9)
        self.assertAlmostEqual(pure["front_disc_temp_rise_K"], 58.99191325, places=6)
        self.assertAlmostEqual(pure["rear_disc_temp_rise_K"], 42.04514544, places=6)

    def test_thermal_material_steel_and_initial_temp(self):
        res = brake_result("--disc-material", "steel", "--disc-initial-temp", "40")
        th = res["results"]["thermal"]
        self.assertEqual(th["disc_material"], "steel")
        self.assertAlmostEqual(th["disc_density_kg_m3"], 7850.0)
        self.assertAlmostEqual(th["disc_specific_heat_j_kgk"], 460.0)
        self.assertAlmostEqual(
            th["pure_friction"]["front_disc_final_temp_c"],
            40.0 + th["pure_friction"]["front_disc_temp_rise_K"],
            places=9,
        )
        mf = 7850 * math.pi * (0.14 ** 2 - 0.095 ** 2) * 0.028
        self.assertAlmostEqual(th["front_disc_mass_kg"], mf, places=9)

    def test_regen_relations_defaults(self):
        rg = self.r["regen"]
        th = self.r["thermal"]
        e_kin = th["kinetic_energy_J"]
        self.assertEqual(rg["driven_axle"], "rear")
        env = rg["envelope"]
        self.assertAlmostEqual(env["torque_limited_force_N"], 300 * 8 * 0.92 / 0.32, places=9)
        self.assertAlmostEqual(env["motor_power_limited_force_at_v0_N"], 60000 * 0.92 / (100 / 3.6), places=9)
        self.assertAlmostEqual(env["base_speed_kmh"], 28.8, places=9)
        self.assertAlmostEqual(env["battery_charge_limited_force_at_v0_N"], 40000 / (0.75 * (100 / 3.6)), places=9)
        self.assertAlmostEqual(env["stability_fraction_cap_force_N"], 0.7 * 9750.0, places=9)
        n_r = self.r["operating_point"]["rear_normal_load_N"]
        self.assertAlmostEqual(env["adhesion_cap_driven_axle_N"], 0.9 * n_r, places=9)
        self.assertGreater(rg["wheel_regen_energy_J"], 0.0)
        self.assertLess(rg["wheel_regen_energy_J"], e_kin)
        self.assertAlmostEqual(rg["battery_regen_energy_J"], rg["wheel_regen_energy_J"] * 0.75, places=6)
        self.assertAlmostEqual(rg["recovery_ratio_battery"], rg["battery_regen_energy_J"] / e_kin, places=12)
        self.assertAlmostEqual(rg["friction_residual_energy_J"], e_kin - rg["wheel_regen_energy_J"], places=6)
        wr = th["with_regen"]
        self.assertAlmostEqual(wr["regen_wheel_energy_J"], rg["wheel_regen_energy_J"], places=9)
        self.assertAlmostEqual(wr["residual_friction_energy_J"], e_kin - rg["wheel_regen_energy_J"], places=6)
        self.assertLess(wr["front_disc_temp_rise_K"], th["pure_friction"]["front_disc_temp_rise_K"])

    def test_regen_fraction_cap_analytic(self):
        # 构造只有“稳定性比例上限”生效的算例：回馈力 = 0.5·m·a 恒定，
        # 最低回馈车速 0 → 轮端回馈能量 = 0.5·F_total·s_stop = 0.5·(½ m v0²) = 0.5·E_kin
        res = brake_result(
            "--drive-axle", "front",
            "--regen-min-speed", "0",
            "--motor-max-power", "1000",
            "--motor-max-torque", "10000",
            "--battery-charge-power-max", "1000",
            "--regen-max-fraction", "0.5",
        )
        e_kin = res["results"]["thermal"]["kinetic_energy_J"]
        rg = res["results"]["regen"]
        self.assertAlmostEqual(rg["wheel_regen_energy_J"], 0.5 * e_kin, places=3)
        self.assertAlmostEqual(rg["battery_regen_energy_J"], 0.5 * e_kin * 0.75, places=3)
        self.assertAlmostEqual(rg["recovery_ratio_wheel"], 0.5, places=9)

    def test_regen_zero_when_below_cutoff(self):
        res = brake_result("--regen-min-speed", "100")
        rg = res["results"]["regen"]
        self.assertEqual(rg["wheel_regen_energy_J"], 0.0)
        self.assertEqual(rg["battery_regen_energy_J"], 0.0)
        self.assertEqual(rg["recovery_ratio_battery"], 0.0)
        self.assertEqual(rg["peak_wheel_regen_power_kw"], 0.0)

    def test_regen_zero_fraction(self):
        res = brake_result("--regen-max-fraction", "0")
        rg = res["results"]["regen"]
        self.assertEqual(rg["wheel_regen_energy_J"], 0.0)
        self.assertEqual(rg["friction_residual_energy_J"], res["results"]["thermal"]["kinetic_energy_J"])

    def test_zero_cg_height(self):
        res = brake_result("--cg-height", "0")
        dist = res["results"]["distribution"]
        self.assertIsNone(dist["synchronous_adhesion_coeff"])
        self.assertTrue(any("同步附着系数" in w and "不适用" in w for w in res["warnings"]))
        self.assertEqual(dist["ideal_front_ratio_at_operating_point"], 0.56)

    def test_low_mu_warning(self):
        res = brake_result("--mu", "0.3")
        self.assertTrue(any("超过路面附着系数" in w for w in res["warnings"]))
        self.assertTrue(any("附着受限" in w for w in res["warnings"]))

    def test_rear_axle_unloaded_case(self):
        res = brake_result("--cg-height", "2.5", "--wheelbase", "2.7", "--z", "0.5")
        self.assertLessEqual(res["results"]["operating_point"]["rear_normal_load_N"], 0.0)
        self.assertIsNone(res["results"]["distribution"]["rear_adhesion_utilization"])
        self.assertTrue(any("后轴法向载荷" in w for w in res["warnings"]))

    def test_brake_invalid_inputs(self):
        cases = [
            (["--mass", "0"], "整车质量"),
            (["--mass", "-100"], "整车质量"),
            (["--wheelbase", "0"], "轴距"),
            (["--cg-height", "2.7"], "质心高度"),
            (["--front-static-ratio", "1.0"], "前轴静态轴荷"),
            (["--mu", "0"], "路面附着系数"),
            (["--v0", "0"], "制动初速度"),
            (["--decel", "0"], "制动减速度"),
            (["--decel", "5", "--z", "0.5"], "不能同时指定"),
            (["--z", "-0.2"], "制动强度"),
            (["--brake-force-split", "1.0"], "制动力分配系数"),
            (["--pedal-ratio", "0"], "踏板杠杆比"),
            (["--linkage-efficiency", "1.2"], "机构效率"),
            (["--linkage-efficiency", "0"], "机构效率"),
            (["--master-cylinder-diameter", "0"], "主缸直径"),
            (["--front-piston-area", "0"], "前制动钳活塞面积"),
            (["--rear-piston-area", "-1"], "后制动钳活塞面积"),
            (["--pad-friction-coeff", "1.5"], "制动衬块摩擦系数"),
            (["--front-disc-diameter", "80"], "前制动盘外径"),
            (["--rear-disc-diameter", "80"], "后制动盘外径"),
            (["--front-disc-thickness", "0"], "前制动盘厚度"),
            (["--pad-clearance", "-0.1"], "衬块-盘间隙"),
            (["--line-compliance-volume", "-1"], "管路膨胀"),
            (["--motor-max-power", "-1"], "电机峰值功率"),
            (["--motor-max-torque", "-1"], "电机峰值扭矩"),
            (["--regen-ratio", "0"], "回馈传动比"),
            (["--drivetrain-efficiency", "0"], "传动系效率"),
            (["--regen-eff", "1.1"], "回馈总效率"),
            (["--battery-charge-power-max", "0"], "电池允许充电功率"),
            (["--regen-max-fraction", "1.5"], "回馈占整车制动力需求最大比例"),
            (["--regen-min-speed", "-5"], "回馈最低车速阈值"),
        ]
        for args, keyword in cases:
            with self.subTest(args=args):
                with self.assertRaises(ev_calc.InputError) as cm:
                    brake_result(*args)
                self.assertIn(keyword, str(cm.exception))

    def test_brake_non_finite_rejected(self):
        for args in (["--mass", "nan"], ["--mu", "inf"], ["--v0=-inf"]):
            with self.subTest(args=args):
                with self.assertRaises(ev_calc.InputError):
                    brake_result(*args)

    def test_brake_markdown_contains_units_and_sections(self):
        md = ev_calc.render_brake_md(self.res)
        for token in (
            "输入参数回显",
            "理想 I 曲线与实际 β 线对比",
            "同步附着系数",
            "制动器扭矩、管路压力与踏板估算",
            "制动器热负荷",
            "能量回收边界与可回收能量",
            "假设与简化",
            "未评估项",
            "免责声明",
            "N·m",
            "MPa",
            "J",
        ):
            self.assertIn(token, md)
        self.assertNotIn("nan", md.lower())
        self.assertNotIn("inf", md.lower())


class TestLapHandCalc(unittest.TestCase):
    """lap-energy 手算校核与边界。"""

    BASE_ARGS = [
        "--mass", "1000",
        "--cd", "0.5",
        "--frontal-area", "2.0",
        "--air-density", "1.2",
        "--rolling-coeff", "0.01",
        "--gravity", "9.8",
        "--wheel-radius", "0.3",
        "--gear-ratio", "5",
        "--drivetrain-efficiency", "0.9",
        "--motor-efficiency", "0.8",
        "--rotating-mass-factor", "1.0",
        "--motor-max-torque", "1000",
        "--motor-max-power", "1000",
        "--motor-max-speed", "20000",
        "--battery-capacity", "50",
        "--soc-init", "80",
        "--battery-nominal-voltage", "400",
        "--aux-power", "0",
        "--regen-min-speed", "5",
    ]

    def test_constant_speed_and_uniform_accel(self):
        csv_text = "time_s,speed_kmh\n0,36\n10,36\n20,72\n"
        with temp_csv(csv_text) as path:
            res = lap_result("--cycle-csv", path, *self.BASE_ARGS)
        cycle = res["cycle"]
        self.assertEqual(cycle["source"], "csv")
        self.assertEqual(cycle["csv_name"], "cycle.csv")
        self.assertIsNone(cycle["synthetic_points"])
        self.assertEqual(cycle["segment_count"], 2)
        self.assertAlmostEqual(cycle["distance_m"], 250.0, places=9)
        self.assertAlmostEqual(cycle["duration_s"], 20.0, places=9)
        self.assertAlmostEqual(cycle["max_speed_kmh"], 72.0, places=9)
        seg1, seg2 = res["results"]["segments"]
        # 段 1：恒速 36 km/h = 10 m/s
        self.assertAlmostEqual(seg1["f_aero_N"], 60.0, places=9)
        self.assertAlmostEqual(seg1["f_roll_N"], 98.0, places=9)
        self.assertAlmostEqual(seg1["f_inertia_N"], 0.0, places=9)
        self.assertAlmostEqual(seg1["f_wheel_N"], 158.0, places=9)
        self.assertAlmostEqual(seg1["power_wheel_kw"], 1.58, places=9)
        self.assertAlmostEqual(seg1["motor_speed_rpm"], 10 / 0.3 * 5 * 60 / (2 * math.pi), places=6)
        self.assertAlmostEqual(seg1["motor_torque_nm"], 158 * 0.3 / (5 * 0.9), places=9)
        self.assertAlmostEqual(seg1["power_battery_kw"], 1.58 / (0.9 * 0.8), places=9)
        self.assertAlmostEqual(seg1["energy_battery_wh"], 2194.4444444444443 * 10 / 3600, places=9)
        # 段 2：36→72 km/h（10→20 m/s），10 s，a=1 m/s²，中点 15 m/s
        self.assertAlmostEqual(seg2["accel_mps2"], 1.0, places=9)
        self.assertAlmostEqual(seg2["f_aero_N"], 135.0, places=9)
        self.assertAlmostEqual(seg2["f_roll_N"], 98.0, places=9)
        self.assertAlmostEqual(seg2["f_inertia_N"], 1000.0, places=9)
        self.assertAlmostEqual(seg2["f_wheel_N"], 1233.0, places=9)
        self.assertAlmostEqual(seg2["power_wheel_kw"], 18.495, places=9)
        self.assertAlmostEqual(seg2["motor_speed_rpm"], 15 / 0.3 * 5 * 60 / (2 * math.pi), places=6)
        self.assertAlmostEqual(seg2["motor_torque_nm"], 1233 * 0.3 / (5 * 0.9), places=9)
        self.assertAlmostEqual(seg2["power_battery_kw"], 18495 / (0.9 * 0.8) / 1000, places=9)
        self.assertAlmostEqual(seg2["energy_battery_wh"], 25687.5 * 10 / 3600, places=9)
        en = res["results"]["energy"]
        net = 2194.4444444444443 * 10 / 3600 + 25687.5 * 10 / 3600
        self.assertAlmostEqual(en["battery_traction_energy_Wh"], net, places=9)
        self.assertEqual(en["battery_regen_energy_Wh"], 0.0)
        self.assertAlmostEqual(en["battery_net_energy_Wh"], net, places=9)
        self.assertAlmostEqual(en["energy_per_km_Wh"], net / 0.25, places=6)
        self.assertAlmostEqual(en["energy_per_100km_kWh"], net / 0.25 / 10, places=6)
        bat = res["results"]["battery"]
        self.assertAlmostEqual(bat["soc_final_pct"], 80 - (net / 1000) / 50 * 100, places=9)
        self.assertAlmostEqual(bat["energy_consumed_kwh"], net / 1000, places=9)
        self.assertAlmostEqual(bat["remaining_energy_kwh"], 40 - net / 1000, places=9)
        cons = (net / 1000) / 0.25
        self.assertAlmostEqual(bat["estimated_range_remaining_km"], (40 - net / 1000) / cons, places=6)
        self.assertAlmostEqual(bat["estimated_range_full_km"], 50 / cons, places=6)
        peaks = res["results"]["peaks"]
        self.assertAlmostEqual(peaks["peak_battery_discharge_power_kw"], 25687.5 / 1000, places=9)
        self.assertAlmostEqual(peaks["peak_battery_discharge_current_a"], 25687.5 / 400, places=9)
        self.assertAlmostEqual(peaks["peak_motor_speed_rpm"], 15 / 0.3 * 5 * 60 / (2 * math.pi), places=6)
        self.assertAlmostEqual(peaks["peak_motor_torque_nm"], 1233 * 0.3 / (5 * 0.9), places=9)
        cap = res["results"]["capability"]
        self.assertTrue(cap["motor_capability_ok"])
        self.assertEqual(res["warnings"], [])

    def test_uniform_decel_all_regen(self):
        csv_text = "time_s,speed_kmh\n0,72\n4,0\n"
        args = [
            "--mass", "1000",
            "--cd", "0",
            "--frontal-area", "0",
            "--rolling-coeff", "0",
            "--gravity", "9.8",
            "--wheel-radius", "0.3",
            "--gear-ratio", "5",
            "--drivetrain-efficiency", "0.9",
            "--motor-efficiency", "0.8",
            "--regen-eff", "0.75",
            "--rotating-mass-factor", "1.0",
            "--motor-max-torque", "1000",
            "--motor-max-power", "1000",
            "--motor-max-speed", "20000",
            "--regen-max-power", "1000",
            "--regen-min-speed", "0",
            "--battery-capacity", "50",
            "--soc-init", "80",
            "--aux-power", "0",
        ]
        with temp_csv(csv_text) as path:
            res = lap_result("--cycle-csv", path, *args)
        seg = res["results"]["segments"][0]
        self.assertAlmostEqual(seg["accel_mps2"], -5.0, places=9)
        self.assertAlmostEqual(seg["f_wheel_N"], -5000.0, places=9)
        self.assertAlmostEqual(seg["f_regen_N"], -5000.0, places=9)
        self.assertAlmostEqual(seg["f_friction_brake_N"], 0.0, places=9)
        self.assertAlmostEqual(seg["power_battery_kw"], -37.5, places=9)
        self.assertAlmostEqual(seg["motor_torque_nm"], -5000 * 0.3 * 0.9 / 5, places=9)
        en = res["results"]["energy"]
        self.assertAlmostEqual(en["wheel_regen_energy_Wh"], 50 * 1000 * 4 / 3600, places=9)
        self.assertAlmostEqual(en["battery_regen_energy_Wh"], 37.5 * 1000 * 4 / 3600, places=9)
        self.assertAlmostEqual(en["battery_net_energy_Wh"], -37.5 * 1000 * 4 / 3600, places=9)
        self.assertAlmostEqual(en["wheel_friction_brake_energy_Wh"], 0.0, places=9)
        self.assertAlmostEqual(res["results"]["battery"]["soc_final_pct"], 80 + (37.5 * 4 / 3600) / 50 * 100, places=9)
        self.assertGreater(res["results"]["battery"]["soc_final_pct"], 80.0)
        self.assertTrue(any("净电量为负" in w for w in res["warnings"]))
        self.assertIsNone(res["results"]["battery"]["estimated_range_remaining_km"])

    def test_regen_power_limit_clips_and_friction_covers_rest(self):
        csv_text = "time_s,speed_kmh\n0,72\n4,0\n"
        args = [
            "--mass", "1000",
            "--cd", "0",
            "--frontal-area", "0",
            "--rolling-coeff", "0",
            "--gravity", "9.8",
            "--wheel-radius", "0.3",
            "--gear-ratio", "5",
            "--drivetrain-efficiency", "0.9",
            "--motor-efficiency", "0.8",
            "--rotating-mass-factor", "1.0",
            "--motor-max-torque", "1000",
            "--motor-max-power", "1000",
            "--motor-max-speed", "20000",
            "--regen-max-power", "10",
            "--regen-eff", "0.75",
            "--regen-min-speed", "0",
            "--battery-capacity", "50",
            "--soc-init", "80",
            "--aux-power", "0",
        ]
        with temp_csv(csv_text) as path:
            res = lap_result("--cycle-csv", path, *args)
        seg = res["results"]["segments"][0]
        f_cap = 10000 / (0.75 * 10.0)
        self.assertAlmostEqual(seg["f_regen_N"], -f_cap, places=6)
        self.assertAlmostEqual(seg["f_friction_brake_N"], -5000 + f_cap, places=6)
        self.assertAlmostEqual(seg["power_battery_kw"], -10.0, places=9)
        en = res["results"]["energy"]
        self.assertAlmostEqual(en["battery_regen_energy_Wh"], 10 * 1000 * 4 / 3600, places=9)
        self.assertAlmostEqual(en["wheel_friction_brake_energy_Wh"], (5000 - f_cap) * 10 * 4 / 3600, places=9)

    def test_regen_cutoff_at_low_speed(self):
        # 72→0 km/h 匀减速，中点 10 m/s 高于阈值 5 km/h → 正常回馈；
        # 阈值设为 72 km/h（等于初速，高于中点）→ 无回馈，全部摩擦制动
        csv_text = "time_s,speed_kmh\n0,72\n4,0\n"
        args = [
            "--mass", "1000", "--cd", "0", "--frontal-area", "0", "--rolling-coeff", "0",
            "--gravity", "9.8", "--wheel-radius", "0.3", "--gear-ratio", "5",
            "--rotating-mass-factor", "1.0",
            "--motor-max-torque", "1000", "--motor-max-power", "1000", "--motor-max-speed", "20000",
            "--regen-max-power", "1000", "--regen-min-speed", "72", "--aux-power", "0",
        ]
        with temp_csv(csv_text) as path:
            res = lap_result("--cycle-csv", path, *args)
        seg = res["results"]["segments"][0]
        self.assertEqual(seg["f_regen_N"], 0.0)
        self.assertAlmostEqual(seg["f_friction_brake_N"], -5000.0, places=9)
        self.assertEqual(seg["motor_torque_nm"], 0.0)
        self.assertEqual(res["results"]["energy"]["battery_regen_energy_Wh"], 0.0)

    def test_synthetic_example_labeled(self):
        res = lap_result()
        cycle = res["cycle"]
        self.assertEqual(cycle["source"], "synthetic_example")
        self.assertIsNone(cycle["csv_name"])
        self.assertIn("示例", cycle["note"])
        self.assertEqual(len(cycle["synthetic_points"]), 8)
        self.assertEqual(cycle["segment_count"], 7)
        self.assertGreater(res["results"]["energy"]["battery_net_energy_Wh"], 0.0)
        self.assertGreater(res["results"]["energy"]["battery_regen_energy_Wh"], 0.0)
        self.assertLess(res["results"]["battery"]["soc_final_pct"], 80.0)
        self.assertIn("mass", [d["parameter"] for d in res["defaults_used"]])
        md = ev_calc.render_lap_md(res)
        self.assertIn("内置合成示例工况", md)
        self.assertIn("免责声明", md)
        self.assertIn("假设与简化", md)
        self.assertIn("未评估项", md)
        self.assertNotIn("nan", md.lower())

    def test_explicit_param_not_in_defaults(self):
        res = lap_result("--mass", "1400")
        names = [d["parameter"] for d in res["defaults_used"]]
        self.assertNotIn("mass", names)
        self.assertEqual(res["inputs"]["mass_kg"], 1400.0)
        self.assertEqual(res["inputs"]["total_traction_efficiency"], res["inputs"]["drivetrain_efficiency"] * res["inputs"]["motor_efficiency_constant"])

    def test_motor_capability_violations(self):
        csv_text = "time_s,speed_kmh\n0,0\n2,100\n"
        args = [
            "--mass", "1000", "--cd", "0", "--frontal-area", "0", "--rolling-coeff", "0",
            "--gravity", "9.8", "--wheel-radius", "0.3", "--gear-ratio", "5",
            "--drivetrain-efficiency", "0.9", "--motor-efficiency", "0.8",
            "--rotating-mass-factor", "1.0", "--motor-max-torque", "50", "--motor-max-power", "10",
            "--motor-max-speed", "1000", "--aux-power", "0",
        ]
        with temp_csv(csv_text) as path:
            res = lap_result("--cycle-csv", path, *args)
        cap = res["results"]["capability"]
        self.assertFalse(cap["motor_capability_ok"])
        self.assertEqual(cap["segments_exceeding_motor_force"], 1)
        self.assertEqual(cap["segments_exceeding_motor_speed"], 1)
        self.assertAlmostEqual(cap["motor_torque_limit_wheel_force_N"], 50 * 5 * 0.9 / 0.3, places=9)
        self.assertTrue(any("超过电机扭矩/功率能力上限" in w for w in res["warnings"]))
        self.assertTrue(any("超过最高转速上限" in w for w in res["warnings"]))
        seg = res["results"]["segments"][0]
        self.assertFalse(seg["motor_force_capable"])
        self.assertFalse(seg["motor_speed_capable"])

    def test_soc_negative_warning(self):
        res = lap_result("--battery-capacity", "0.05", "--soc-init", "50")
        self.assertLess(res["results"]["battery"]["soc_final_pct"], 0.0)
        self.assertLess(res["results"]["battery"]["remaining_energy_kwh"], 0.0)
        self.assertTrue(any("终止 SOC" in w for w in res["warnings"]))

    def test_zero_distance_cycle(self):
        csv_text = "time_s,speed_kmh\n0,0\n10,0\n"
        with temp_csv(csv_text) as path:
            res = lap_result("--cycle-csv", path, "--aux-power", "500")
        self.assertEqual(res["cycle"]["distance_m"], 0.0)
        self.assertIsNone(res["results"]["energy"]["energy_per_km_Wh"])
        self.assertIsNone(res["results"]["energy"]["energy_per_100km_kWh"])
        self.assertIsNone(res["results"]["battery"]["estimated_range_remaining_km"])
        self.assertAlmostEqual(res["results"]["energy"]["aux_energy_Wh"], 500 * 10 / 3600, places=9)
        self.assertAlmostEqual(res["results"]["energy"]["battery_net_energy_Wh"], 500 * 10 / 3600, places=9)
        self.assertTrue(any("总里程为 0" in w for w in res["warnings"]))

    def test_aux_power_added(self):
        res = lap_result("--aux-power", "300")
        base = lap_result()
        self.assertAlmostEqual(
            res["results"]["energy"]["battery_net_energy_Wh"] - base["results"]["energy"]["battery_net_energy_Wh"],
            300 * base["cycle"]["duration_s"] / 3600.0,
            places=6,
        )

    def test_lap_invalid_inputs(self):
        cases = [
            (["--mass", "0"], "整车质量"),
            (["--cd", "-0.1"], "空气阻力系数"),
            (["--frontal-area", "-1"], "迎风面积"),
            (["--air-density", "0"], "空气密度"),
            (["--rolling-coeff", "-0.01"], "滚动阻力系数"),
            (["--wheel-radius", "0"], "车轮滚动半径"),
            (["--gear-ratio", "0"], "总减速比"),
            (["--drivetrain-efficiency", "0"], "传动系效率"),
            (["--drivetrain-efficiency", "1.2"], "传动系效率"),
            (["--motor-efficiency", "0"], "电机效率"),
            (["--regen-efficiency", "1.1"], "回馈总效率"),
            (["--motor-max-torque", "0"], "电机峰值扭矩"),
            (["--motor-max-power", "0"], "电机峰值功率"),
            (["--motor-max-speed", "0"], "电机最高转速"),
            (["--regen-max-power", "-1"], "回馈功率上限"),
            (["--regen-min-speed", "-1"], "回馈最低车速阈值"),
            (["--battery-capacity", "0"], "电池容量"),
            (["--soc-init", "101"], "初始 SOC"),
            (["--soc-init", "-1"], "初始 SOC"),
            (["--battery-nominal-voltage", "0"], "电池标称电压"),
            (["--rotating-mass-factor", "0"], "旋转质量换算系数"),
            (["--aux-power", "-1"], "辅助负载功率"),
            (["--gravity", "0"], "重力加速度"),
        ]
        for args, keyword in cases:
            with self.subTest(args=args):
                with self.assertRaises(ev_calc.InputError) as cm:
                    lap_result(*args)
                self.assertIn(keyword, str(cm.exception))

    def test_csv_error_cases(self):
        bad_cases = [
            ("time_s,speed\n0,0\n1,1\n", "表头"),
            ("time_s,speed_kmh\n0,abc\n1,1\n", "非数值"),
            ("time_s,speed_kmh\n0,nan\n1,1\n", "有限数值"),
            ("time_s,speed_kmh\n0,-5\n1,1\n", "车速为负"),
            ("time_s,speed_kmh\n0,0\n0,1\n", "严格递增"),
            ("time_s,speed_kmh\n0,0\n2,1\n1,2\n", "严格递增"),
            ("time_s,speed_kmh\n0,0\n", "至少需要 2 个"),
            ("time_s,speed_kmh\n", "至少需要 2 个"),
            ("", "为空"),
            ("time_s,speed_kmh\n0,0\n1\n", "列数不足"),
        ]
        for content, keyword in bad_cases:
            with self.subTest(keyword=keyword, content=content[:30]):
                with temp_csv(content) as path:
                    with self.assertRaises(ev_calc.InputError) as cm:
                        lap_result("--cycle-csv", path)
                    self.assertIn(keyword, str(cm.exception))
        with self.assertRaises(ev_calc.InputError) as cm:
            lap_result("--cycle-csv", str(ROOT / "no_such_cycle.csv"))
        self.assertIn("找不到工况 CSV", str(cm.exception))

    def test_csv_utf8_bom_and_extra_columns(self):
        content = "\ufeffnote,time_s,speed_kmh,extra\nx,0,36,y\nz,10,36,w\n"
        with temp_csv(content, name="bom_cycle.csv") as path:
            res = lap_result("--cycle-csv", path, *self.BASE_ARGS)
        self.assertEqual(res["cycle"]["csv_name"], "bom_cycle.csv")
        self.assertEqual(res["cycle"]["segment_count"], 1)
        self.assertAlmostEqual(res["results"]["energy"]["battery_net_energy_Wh"], 2194.4444444444443 * 10 / 3600, places=6)


class TestCLI(unittest.TestCase):
    """命令行入口、退出码、文件输出与 JSON 结构。"""

    def test_help_exits_zero(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("brake-system", proc.stdout)
        self.assertIn("lap-energy", proc.stdout)
        for args in (["brake-system", "--help"], ["lap-energy", "--help"]):
            with self.subTest(args=args):
                proc = run_cli(*args)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn("--quiet", proc.stdout)
                self.assertIn("--out-json", proc.stdout)

    def test_brake_json_stdout(self):
        proc = run_cli("brake-system", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema"], "ev-brake-energy/brake-system/v1")
        self.assertIn("distribution", data["results"])
        self.assertIn("thermal", data["results"])
        self.assertIn("regen", data["results"])
        self.assertTrue(data["defaults_used"])
        self.assertIn("disclaimer", data)

    def test_lap_json_stdout(self):
        proc = run_cli("lap-energy", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema"], "ev-brake-energy/lap-energy/v1")
        self.assertEqual(data["cycle"]["source"], "synthetic_example")
        self.assertEqual(len(data["results"]["segments"]), 7)
        self.assertIn("energy", data["results"])
        self.assertIn("battery", data["results"])
        self.assertIn("peaks", data["results"])
        self.assertIn("capability", data["results"])

    def test_default_stdout_is_markdown(self):
        proc = run_cli("brake-system")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("# 制动系统计算（brake-system）", proc.stdout)
        self.assertIn("免责声明", proc.stdout)
        proc2 = run_cli("lap-energy")
        self.assertEqual(proc2.returncode, 0, proc2.stderr)
        self.assertIn("# 电动赛车工况能耗仿真（lap-energy）", proc2.stdout)
        self.assertIn("内置合成示例工况", proc2.stdout)

    def test_out_files_and_quiet(self):
        with tempfile.TemporaryDirectory() as td:
            out_json = Path(td) / "sub" / "brake.json"
            out_md = Path(td) / "brake.md"
            proc = run_cli("brake-system", "--quiet", "--out-json", str(out_json), "--out-md", str(out_md))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, "")
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["schema"], "ev-brake-energy/brake-system/v1")
            md = out_md.read_text(encoding="utf-8")
            self.assertIn("# 制动系统计算", md)
            self.assertIn("免责声明", md)
            # 同时 --json 与 --out-md：stdout 为 JSON，文件为 Markdown
            out_md2 = Path(td) / "brake2.md"
            proc2 = run_cli("brake-system", "--json", "--out-md", str(out_md2))
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            self.assertEqual(json.loads(proc2.stdout)["subcommand"], "brake-system")
            self.assertTrue(out_md2.is_file())

    def test_lap_out_files(self):
        with tempfile.TemporaryDirectory() as td:
            out_json = Path(td) / "lap.json"
            out_md = Path(td) / "lap.md"
            proc = run_cli("lap-energy", "--quiet", "--out-json", str(out_json), "--out-md", str(out_md))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, "")
            data = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(data["subcommand"], "lap-energy")
            self.assertIn("逐段结果", out_md.read_text(encoding="utf-8"))

    def test_invalid_cli_exit_code_2_and_chinese_stderr(self):
        cases = [
            (),
            ("unknown-subcommand",),
            ("brake-system", "--mass", "abc"),
            ("brake-system", "--mass", "-5"),
            ("brake-system", "--disc-material", "aluminum"),
            ("brake-system", "--drive-axle", "middle"),
            ("brake-system", "--decel", "5", "--z", "0.5"),
            ("lap-energy", "--soc-init", "120"),
            ("lap-energy", "--cycle-csv", "no_such_file_12345.csv"),
        ]
        for args in cases:
            with self.subTest(args=args):
                proc = run_cli(*args)
                self.assertEqual(proc.returncode, 2, (args, proc.stdout, proc.stderr))
                self.assertTrue(
                    ("参数错误" in proc.stderr) or ("输入错误" in proc.stderr),
                    (args, proc.stderr),
                )
                self.assertTrue(any("\u4e00" <= ch <= "\u9fff" for ch in proc.stderr))
                self.assertEqual(proc.stdout, "")

    def test_json_strict_no_nan(self):
        for args in (["brake-system", "--json"], ["lap-energy", "--json"],
                     ["brake-system", "--json", "--cg-height", "0"],
                     ["brake-system", "--json", "--cg-height", "2.5", "--wheelbase", "2.7", "--z", "0.5"]):
            with self.subTest(args=args):
                proc = run_cli(*args)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                data = json.loads(proc.stdout)
                json.dumps(data, allow_nan=False)

    def test_lap_csv_cli_with_outputs_no_abs_path_in_result(self):
        with tempfile.TemporaryDirectory() as td:
            csv_path = Path(td) / "mini.csv"
            csv_path.write_text("time_s,speed_kmh\n0,36\n10,36\n", encoding="utf-8")
            out_json = Path(td) / "out.json"
            proc = run_cli("lap-energy", "--cycle-csv", str(csv_path), "--quiet", "--out-json", str(out_json))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = out_json.read_text(encoding="utf-8")
            data = json.loads(text)
            self.assertEqual(data["cycle"]["csv_name"], "mini.csv")
            self.assertNotIn(str(Path(td)), text)
            self.assertNotIn(td.replace("\\", "/"), text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
