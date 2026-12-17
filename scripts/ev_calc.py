#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ev-brake-energy: 电动车制动系统计算与工况能耗仿真（纯公式、纯 Python 标准库）。

两个子命令：
  brake-system  制动力分配（I 曲线 / β 线）、同步附着系数、制动器扭矩/管路压力/
                踏板力与行程、制动盘单次温升、能量回收边界与可回收能量
  lap-energy    速度-时间工况（CSV 或内置合成示例）逐段轮端力/功率、电机转速-转矩
                工作点、电池能耗（Wh/km）、回馈回收、续航与峰值电流/功率提示

所有数值均为简化工程估算，不替代实车试验、法规认证或最终制动安全认证。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

SKILL_VERSION = "1.0.0"
G_DEFAULT = 9.81
PARAMETER_NOTE = "未在命令行显式指定的参数使用示例默认值；示例值仅用于演示，车型参数口径请按实车/论文确认。"
DISCLAIMER = (
    "本结果为简化工程估算，仅用于教学、方案对比与初步核算；数值受输入参数与模型假设影响较大，"
    "不替代实车试验、法规认证、最终制动安全认证或零部件选型决策。"
)


class InputError(Exception):
    """输入参数或输入文件非法。"""


class ChineseArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        sys.stderr.write(f"参数错误：{message}\n")
        sys.stderr.write("请用 --help 查看用法；参数/输入错误退出码为 2。\n")
        raise SystemExit(2)


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 参数规格（都是示例默认值；车型参数口径请按实车/论文确认）
# ---------------------------------------------------------------------------
def _spec(label: str, unit: str, default, kind: str = "num") -> dict:
    return {"label": label, "unit": unit, "default": default, "kind": kind}


BRAKE_SPECS = {
    "mass": _spec("整车质量 m", "kg", 1500.0),
    "wheelbase": _spec("轴距 L", "m", 2.70),
    "cg_height": _spec("质心高度 h_g", "m", 0.50),
    "front_static_ratio": _spec("前轴静态轴荷分配比例 w_f", "-", 0.56),
    "road_friction": _spec("路面附着系数 μ", "-", 0.90),
    "initial_speed": _spec("制动初速度 v0", "km/h", 100.0),
    "wheel_radius": _spec("车轮滚动半径 r_w", "m", 0.32),
    "pedal_ratio": _spec("踏板杠杆比 i_p", "-", 4.0),
    "linkage_efficiency": _spec("踏板/推杆机构效率 η_link", "-", 0.85),
    "master_cylinder_diameter": _spec("主缸直径 d_mc", "mm", 22.0),
    "front_piston_area": _spec("前制动钳单侧活塞面积 A_pf", "cm^2", 25.0),
    "rear_piston_area": _spec("后制动钳单侧活塞面积 A_pr", "cm^2", 14.0),
    "pad_friction": _spec("制动衬块摩擦系数 μ_p", "-", 0.38),
    "front_disc_diameter": _spec("前制动盘外径 D_f", "mm", 280.0),
    "rear_disc_diameter": _spec("后制动盘外径 D_r", "mm", 240.0),
    "pad_height": _spec("摩擦衬块径向高度 h_pad", "mm", 45.0),
    "front_disc_thickness": _spec("前制动盘厚度 t_f", "mm", 28.0),
    "rear_disc_thickness": _spec("后制动盘厚度 t_r", "mm", 22.0),
    "pad_clearance": _spec("单侧衬块-盘间隙 s_clear", "mm", 0.15),
    "line_compliance": _spec("管路膨胀等效容积 V_line", "mL", 1.0),
    "disc_material": _spec("制动盘材料", "-", "cast_iron", kind="str"),
    "disc_initial_temp": _spec("制动盘初始温度 T0", "°C", 25.0),
    "motor_max_power": _spec("电机峰值功率 P_m_max", "kW", 60.0),
    "motor_max_torque": _spec("电机峰值扭矩 T_m_max", "N·m", 300.0),
    "regen_ratio": _spec("回馈传动比 i_g", "-", 8.0),
    "drivetrain_efficiency": _spec("传动系效率 η_dt", "-", 0.92),
    "regen_efficiency": _spec("回馈总效率（轮端→电池）η_reg", "-", 0.75),
    "battery_charge_power_max": _spec("电池允许充电功率 P_chg_max", "kW", 40.0),
    "regen_max_fraction": _spec("回馈占整车制动力需求最大比例 f_reg", "-", 0.70),
    "drive_axle": _spec("驱动轴", "-", "rear", kind="str"),
    "regen_min_speed": _spec("回馈最低车速阈值 v_min", "km/h", 5.0),
}

DISC_MATERIALS = {
    "cast_iron": {"label": "铸铁", "density": 7200.0, "specific_heat": 500.0},
    "steel": {"label": "钢", "density": 7850.0, "specific_heat": 460.0},
    "carbon_ceramic": {"label": "碳陶", "density": 2500.0, "specific_heat": 800.0},
}

BRAKE_INPUT_ORDER = [
    ("mass_kg", "mass", "kg"),
    ("wheelbase_m", "wheelbase", "m"),
    ("cg_height_m", "cg_height", "m"),
    ("front_static_ratio", "front_static_ratio", "-"),
    ("road_friction_coeff", "road_friction", "-"),
    ("initial_speed_kmh", "initial_speed", "km/h"),
    ("deceleration_mps2", None, "m/s^2"),
    ("braking_intensity_z", None, "-"),
    ("wheel_radius_m", "wheel_radius", "m"),
    ("brake_force_split_beta", None, "-"),
    ("pedal_ratio", "pedal_ratio", "-"),
    ("linkage_efficiency", "linkage_efficiency", "-"),
    ("master_cylinder_diameter_mm", "master_cylinder_diameter", "mm"),
    ("front_piston_area_cm2", "front_piston_area", "cm^2"),
    ("rear_piston_area_cm2", "rear_piston_area", "cm^2"),
    ("pad_friction_coeff", "pad_friction", "-"),
    ("front_disc_diameter_mm", "front_disc_diameter", "mm"),
    ("rear_disc_diameter_mm", "rear_disc_diameter", "mm"),
    ("pad_height_mm", "pad_height", "mm"),
    ("front_disc_thickness_mm", "front_disc_thickness", "mm"),
    ("rear_disc_thickness_mm", "rear_disc_thickness", "mm"),
    ("pad_clearance_mm", "pad_clearance", "mm"),
    ("line_compliance_volume_ml", "line_compliance", "mL"),
    ("disc_material", "disc_material", "-"),
    ("disc_initial_temp_c", "disc_initial_temp", "°C"),
    ("motor_max_power_kw", "motor_max_power", "kW"),
    ("motor_max_torque_nm", "motor_max_torque", "N·m"),
    ("regen_ratio", "regen_ratio", "-"),
    ("drivetrain_efficiency", "drivetrain_efficiency", "-"),
    ("regen_efficiency_wheel_to_battery", "regen_efficiency", "-"),
    ("battery_charge_power_max_kw", "battery_charge_power_max", "kW"),
    ("regen_max_fraction", "regen_max_fraction", "-"),
    ("drive_axle", "drive_axle", "-"),
    ("regen_min_speed_kmh", "regen_min_speed", "km/h"),
]


def _resolve_params(args: argparse.Namespace, specs: dict):
    values, sources, defaults_used = {}, {}, []
    for key, spec in specs.items():
        raw = getattr(args, key)
        if raw is None:
            values[key] = spec["default"]
            sources[key] = "default_example"
            defaults_used.append({
                "parameter": key,
                "value": spec["default"],
                "unit": spec["unit"],
                "note": "示例值，车型参数口径请按实车/论文确认",
            })
        else:
            values[key] = raw
            sources[key] = "user"
    return values, sources, defaults_used


def _ensure_finite(values: dict, specs: dict) -> None:
    for key, spec in specs.items():
        if spec["kind"] == "str":
            if not isinstance(values[key], str) or not values[key]:
                raise InputError(f"{spec['label']}（--{key}）必须是非空字符串。")
            continue
        val = values[key]
        if not isinstance(val, (int, float)) or not math.isfinite(float(val)):
            raise InputError(f"{spec['label']}（--{key}）必须是有限数值。")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise InputError(message)


def _require_unit_interval(flag: str, label: str, value: float, *, allow_zero: bool = False) -> None:
    low_ok = value >= 0.0 if allow_zero else value > 0.0
    _require(low_ok and value <= 1.0, f"{label}（--{flag}）必须在{'[0, 1]' if allow_zero else '(0, 1]'} 范围内，当前为 {value}。")


# ---------------------------------------------------------------------------
# brake-system 计算
# ---------------------------------------------------------------------------
def compute_brake_system(args: argparse.Namespace) -> dict:
    values, sources, defaults_used = _resolve_params(args, BRAKE_SPECS)
    _ensure_finite(values, BRAKE_SPECS)

    if args.decel is not None and args.z is not None:
        raise InputError("不能同时指定 --decel 与 --z：制动强度 z = 减速度 a / g，只保留一个输入。")
    if args.decel is not None:
        decel = float(args.decel)
        _require(math.isfinite(decel) and decel > 0, "制动减速度（--decel）必须为大于 0 的有限数值。")
        z = decel / G_DEFAULT
        decel_source, z_source = "user", "derived_from_decel"
    elif args.z is not None:
        z = float(args.z)
        _require(math.isfinite(z) and z > 0, "制动强度（--z）必须为大于 0 的有限数值。")
        decel = z * G_DEFAULT
        decel_source, z_source = "derived_from_z", "user"
    else:
        decel = 6.5
        z = decel / G_DEFAULT
        decel_source, z_source = "default_example", "derived_from_decel"
        defaults_used.append({
            "parameter": "deceleration_mps2",
            "value": decel,
            "unit": "m/s^2",
            "note": "示例值，车型参数口径请按实车/论文确认",
        })

    mass = values["mass"]
    wheelbase = values["wheelbase"]
    cg_height = values["cg_height"]
    w_f = values["front_static_ratio"]
    mu = values["road_friction"]
    v0_kmh = values["initial_speed"]
    r_w = values["wheel_radius"]
    pedal_ratio = values["pedal_ratio"]
    eta_link = values["linkage_efficiency"]
    d_mc_mm = values["master_cylinder_diameter"]
    a_pf_cm2 = values["front_piston_area"]
    a_pr_cm2 = values["rear_piston_area"]
    mu_pad = values["pad_friction"]
    d_f_mm = values["front_disc_diameter"]
    d_r_mm = values["rear_disc_diameter"]
    h_pad_mm = values["pad_height"]
    t_f_mm = values["front_disc_thickness"]
    t_r_mm = values["rear_disc_thickness"]
    s_clear_mm = values["pad_clearance"]
    v_line_ml = values["line_compliance"]
    material_key = values["disc_material"]
    t_init_c = values["disc_initial_temp"]
    p_motor_kw = values["motor_max_power"]
    t_motor_max = values["motor_max_torque"]
    i_regen = values["regen_ratio"]
    eta_dt = values["drivetrain_efficiency"]
    eta_reg = values["regen_efficiency"]
    p_chg_kw = values["battery_charge_power_max"]
    f_reg_max = values["regen_max_fraction"]
    drive_axle = values["drive_axle"]
    v_min_kmh = values["regen_min_speed"]

    _require(mass > 0, "整车质量（--mass）必须大于 0。")
    _require(wheelbase > 0, "轴距（--wheelbase）必须大于 0。")
    _require(0.0 <= cg_height < wheelbase, "质心高度（--cg-height）必须满足 0 ≤ h_g < 轴距 L。")
    _require(0.0 < w_f < 1.0, "前轴静态轴荷分配比例（--front-static-ratio）必须在 (0, 1) 范围内。")
    _require(mu > 0, "路面附着系数（--mu）必须大于 0。")
    _require(v0_kmh > 0, "制动初速度（--v0）必须大于 0。")
    _require(r_w > 0, "车轮滚动半径（--wheel-radius）必须大于 0。")
    beta_user = args.brake_force_split
    if beta_user is not None:
        _require(math.isfinite(beta_user) and 0.0 < beta_user < 1.0,
                 "制动力分配系数 β（--brake-force-split）必须在 (0, 1) 范围内。")
    _require(pedal_ratio > 0, "踏板杠杆比（--pedal-ratio）必须大于 0。")
    _require_unit_interval("linkage-efficiency", "踏板/推杆机构效率", eta_link)
    _require(d_mc_mm > 0, "主缸直径（--master-cylinder-diameter）必须大于 0。")
    _require(a_pf_cm2 > 0, "前制动钳活塞面积（--front-piston-area）必须大于 0。")
    _require(a_pr_cm2 > 0, "后制动钳活塞面积（--rear-piston-area）必须大于 0。")
    _require_unit_interval("pad-friction-coeff", "制动衬块摩擦系数", mu_pad)
    _require(d_f_mm > 2.0 * h_pad_mm, "前制动盘外径必须大于 2×衬块径向高度（--front-disc-diameter / --pad-height）。")
    _require(d_r_mm > 2.0 * h_pad_mm, "后制动盘外径必须大于 2×衬块径向高度（--rear-disc-diameter / --pad-height）。")
    _require(t_f_mm > 0, "前制动盘厚度（--front-disc-thickness）必须大于 0。")
    _require(t_r_mm > 0, "后制动盘厚度（--rear-disc-thickness）必须大于 0。")
    _require(s_clear_mm >= 0, "衬块-盘间隙（--pad-clearance）不能为负。")
    _require(v_line_ml >= 0, "管路膨胀等效容积（--line-compliance-volume）不能为负。")
    _require(material_key in DISC_MATERIALS, "制动盘材料（--disc-material）仅支持 cast_iron、steel、carbon_ceramic。")
    _require(p_motor_kw >= 0, "电机峰值功率（--motor-max-power）不能为负。")
    _require(t_motor_max >= 0, "电机峰值扭矩（--motor-max-torque）不能为负。")
    _require(i_regen > 0, "回馈传动比（--regen-ratio）必须大于 0。")
    _require_unit_interval("drivetrain-efficiency", "传动系效率", eta_dt)
    _require_unit_interval("regen-eff", "回馈总效率", eta_reg)
    _require(p_chg_kw > 0, "电池允许充电功率（--battery-charge-power-max）必须大于 0。")
    _require(0.0 <= f_reg_max <= 1.0, "回馈占整车制动力需求最大比例（--regen-max-fraction）必须在 [0, 1] 范围内。")
    _require(drive_axle in ("front", "rear"), "驱动轴（--drive-axle）仅支持 front 或 rear。")
    _require(v_min_kmh >= 0, "回馈最低车速阈值（--regen-min-speed）不能为负。")

    warnings = []

    # --- 工况点与轴荷转移 ---
    v0 = v0_kmh / 3.6
    g_force = mass * G_DEFAULT
    k = cg_height / wheelbase
    w_r = 1.0 - w_f
    f_total = mass * decel
    n_f = g_force * (w_f + k * z)
    n_r = g_force * (w_r - k * z)
    bias_terms = {
        "front": a_pf_cm2 * (d_f_mm / 2.0 - h_pad_mm / 2.0),
        "rear": a_pr_cm2 * (d_r_mm / 2.0 - h_pad_mm / 2.0),
    }
    beta_hw = bias_terms["front"] / (bias_terms["front"] + bias_terms["rear"])
    if beta_user is not None:
        beta = beta_user
        beta_source = "user"
    else:
        beta = beta_hw
        beta_source = "hardware_derived"

    ideal_front_ratio = w_f + k * z
    ideal_front_force = f_total * ideal_front_ratio
    ideal_rear_force = f_total * (w_r - k * z)
    actual_front_force = beta * f_total
    actual_rear_force = (1.0 - beta) * f_total

    if n_r <= 0.0:
        warnings.append("当前制动强度下后轴法向载荷 ≤ 0（理想 I 曲线越界），请检查质心高度/轴距/制动强度。")
        eps_r = None
    else:
        eps_r = actual_rear_force / n_r
    eps_f = actual_front_force / n_f
    eps_values = [x for x in (eps_f, eps_r) if x is not None]
    required_mu_max = max(eps_values) if eps_values else None
    if required_mu_max is not None and required_mu_max > mu + 1e-12:
        warnings.append(
            f"当前工况所需附着系数（最大 {required_mu_max:.3f}）超过路面附着系数 μ={mu:.3f}："
            "车轮将先抱死/无法按该减速度制动，结果只作需求参考。"
        )
    if beta_source == "user" and abs(beta - beta_hw) > 0.005:
        warnings.append(
            f"给定 β={beta:.3f} 与制动器硬件几何推导 β_hw={beta_hw:.3f} 不一致："
            "固定液压硬件无法直接实现该分配，需要比例阀/EBD 或调整活塞面积/制动盘尺寸。"
        )

    if k > 0:
        phi0 = (beta - w_f) / k
        if phi0 < 0:
            warnings.append("同步附着系数 φ0 为负（β 小于静态前轴荷比例 w_f），说明该分配下前/后轴抱死顺序与理想曲线无交点，请核对 β 与 w_f。")
    else:
        phi0 = None
        warnings.append("质心高度为 0（无轴荷转移），同步附着系数 φ0 不适用。")

    front_denom = beta - mu * k
    front_lock_z = (mu * w_f / front_denom) if front_denom > 1e-12 else None
    rear_denom = (1.0 - beta) + mu * k
    rear_lock_z = (mu * w_r / rear_denom) if rear_denom > 1e-12 else None
    if front_lock_z is None and rear_lock_z is None:
        first_lock = "none"
        z_limit = None
    elif front_lock_z is None:
        first_lock, z_limit = "rear", rear_lock_z
    elif rear_lock_z is None:
        first_lock, z_limit = "front", front_lock_z
    elif abs(front_lock_z - rear_lock_z) <= 1e-9:
        first_lock, z_limit = "simultaneous", front_lock_z
    elif front_lock_z < rear_lock_z:
        first_lock, z_limit = "front", front_lock_z
    else:
        first_lock, z_limit = "rear", rear_lock_z
    adhesion_limited_decel = z_limit * G_DEFAULT if z_limit is not None else None
    if z_limit is not None and z_limit < z - 1e-9:
        warnings.append(
            f"按当前 β 与路面 μ，附着受限的制动强度约 {z_limit:.3f}（减速度 {adhesion_limited_decel:.2f} m/s²），"
            f"低于目标 z={z:.3f}，实际将先抱死无法达到目标减速度。"
        )

    i_curve = []
    for i in range(1, 11):
        zc = round(i * 0.1, 1)
        fc_total = mass * G_DEFAULT * zc
        ideal_ratio_c = w_f + k * zc
        i_curve.append({
            "z": zc,
            "a_mps2": zc * G_DEFAULT,
            "ideal_front_ratio": ideal_ratio_c,
            "ideal_front_force_N": fc_total * ideal_ratio_c,
            "ideal_rear_force_N": fc_total * (w_r - k * zc),
            "actual_front_force_N": beta * fc_total,
            "actual_rear_force_N": (1.0 - beta) * fc_total,
        })

    # --- 制动器硬件 / 管路压力 / 踏板 ---
    r_eff_f = (d_f_mm / 2.0 - h_pad_mm / 2.0) / 1000.0
    r_eff_r = (d_r_mm / 2.0 - h_pad_mm / 2.0) / 1000.0
    a_pf_m2 = a_pf_cm2 * 1e-4
    a_pr_m2 = a_pr_cm2 * 1e-4
    f_fw = actual_front_force / 2.0
    f_rw = actual_rear_force / 2.0
    t_fw = f_fw * r_w
    t_rw = f_rw * r_w
    p_f_pa = t_fw / (2.0 * mu_pad * a_pf_m2 * r_eff_f)
    p_r_pa = t_rw / (2.0 * mu_pad * a_pr_m2 * r_eff_r)
    p_adopt = max(p_f_pa, p_r_pa)
    pressure_mismatch_mpa = abs(p_f_pa - p_r_pa) / 1e6
    if pressure_mismatch_mpa < 1e-9:
        pressure_mismatch_mpa = 0.0
    if pressure_mismatch_mpa > 0.005 * max(p_f_pa, p_r_pa, 1.0) / 1e6:
        warnings.append(
            f"前/后轴所需管路压力不一致（前 {p_f_pa / 1e6:.3f} MPa，后 {p_r_pa / 1e6:.3f} MPa）："
            "单回路固定硬件无法同时满足，需要比例阀/EBD；踏板力按较大压力估算。"
        )
    clamp_f = p_f_pa * a_pf_m2
    clamp_r = p_r_pa * a_pr_m2
    a_mc_mm2 = math.pi * d_mc_mm ** 2 / 4.0
    a_mc_m2 = a_mc_mm2 * 1e-6
    pedal_force_f = p_f_pa * a_mc_m2 / (pedal_ratio * eta_link)
    pedal_force_r = p_r_pa * a_mc_m2 / (pedal_ratio * eta_link)
    pedal_force = p_adopt * a_mc_m2 / (pedal_ratio * eta_link)

    a_pf_mm2 = a_pf_cm2 * 100.0
    a_pr_mm2 = a_pr_cm2 * 100.0
    v_front_ml = 4.0 * a_pf_mm2 * s_clear_mm / 1000.0
    v_rear_ml = 4.0 * a_pr_mm2 * s_clear_mm / 1000.0
    v_total_ml = v_front_ml + v_rear_ml + v_line_ml
    stroke_mc_mm = v_total_ml * 1000.0 / a_mc_mm2
    pedal_travel_mm = pedal_ratio * stroke_mc_mm

    # --- 热负荷 ---
    rho = DISC_MATERIALS[material_key]["density"]
    cp = DISC_MATERIALS[material_key]["specific_heat"]
    r_o_f, r_i_f = d_f_mm / 2000.0, (d_f_mm / 2.0 - h_pad_mm) / 1000.0
    r_o_r, r_i_r = d_r_mm / 2000.0, (d_r_mm / 2.0 - h_pad_mm) / 1000.0
    disc_mass_f = rho * math.pi * (r_o_f ** 2 - r_i_f ** 2) * (t_f_mm / 1000.0)
    disc_mass_r = rho * math.pi * (r_o_r ** 2 - r_i_r ** 2) * (t_r_mm / 1000.0)
    e_kin = 0.5 * mass * v0 ** 2

    def _thermal_block(residual_friction_energy: float, regen_wheel_energy: float) -> dict:
        front_total = beta * residual_friction_energy
        rear_total = (1.0 - beta) * residual_friction_energy
        per_f = front_total / 2.0
        per_r = rear_total / 2.0
        dt_f = per_f / (disc_mass_f * cp)
        dt_r = per_r / (disc_mass_r * cp)
        return {
            "regen_wheel_energy_J": regen_wheel_energy,
            "residual_friction_energy_J": residual_friction_energy,
            "front_axle_energy_J": front_total,
            "rear_axle_energy_J": rear_total,
            "energy_per_front_disc_J": per_f,
            "energy_per_rear_disc_J": per_r,
            "front_disc_mass_kg": disc_mass_f,
            "rear_disc_mass_kg": disc_mass_r,
            "front_disc_temp_rise_K": dt_f,
            "rear_disc_temp_rise_K": dt_r,
            "front_disc_final_temp_c": t_init_c + dt_f,
            "rear_disc_final_temp_c": t_init_c + dt_r,
        }

    # --- 能量回收边界与可回收能量 ---
    v_min = v_min_kmh / 3.6
    f_torque_cap = t_motor_max * i_regen * eta_dt / r_w
    p_motor_wheel = p_motor_kw * 1000.0 * eta_dt
    p_chg_w = p_chg_kw * 1000.0
    f_frac_cap = f_reg_max * mass * decel
    n_driven = n_r if drive_axle == "rear" else n_f
    f_adh_cap = max(0.0, mu * n_driven)

    def regen_force_at(v: float) -> float:
        if v <= 0.0 or v <= v_min:
            return 0.0
        caps = [f_torque_cap, f_frac_cap, f_adh_cap]
        if p_motor_wheel > 0.0:
            caps.append(p_motor_wheel / v)
        else:
            caps.append(0.0)
        if eta_reg > 0.0:
            caps.append(p_chg_w / (eta_reg * v))
        return max(0.0, min(caps))

    s_stop = v0 * v0 / (2.0 * decel)
    s_regen_end = max(0.0, (v0 * v0 - min(v_min, v0) ** 2) / (2.0 * decel))
    n_steps = 4000
    e_wheel_regen = 0.0
    if s_regen_end > 0.0:
        ds = s_regen_end / n_steps
        for i in range(n_steps):
            s_mid = (i + 0.5) * ds
            v_s = math.sqrt(max(0.0, v0 * v0 - 2.0 * decel * s_mid))
            e_wheel_regen += regen_force_at(v_s) * ds
    e_batt_regen = e_wheel_regen * eta_reg
    f_reg_at_v0 = regen_force_at(v0)
    peak_regen_power_kw = f_reg_at_v0 * v0 / 1000.0
    peak_regen_motor_torque = f_reg_at_v0 * r_w * eta_dt / i_regen if i_regen > 0 else 0.0
    residual_friction = max(0.0, e_kin - e_wheel_regen)

    thermal_pure = _thermal_block(e_kin, 0.0)
    thermal_regen = _thermal_block(residual_friction, e_wheel_regen)
    # 纯摩擦块不需要回馈字段，保留结构一致即可

    inputs = {}
    for out_key, spec_key, _unit in BRAKE_INPUT_ORDER:
        if spec_key is None:
            continue
        inputs[out_key] = values[spec_key]
    inputs["deceleration_mps2"] = decel
    inputs["braking_intensity_z"] = z
    inputs["brake_force_split_beta"] = beta_user

    input_sources = {}
    for out_key, spec_key, _unit in BRAKE_INPUT_ORDER:
        if spec_key is None:
            continue
        input_sources[out_key] = sources[spec_key]
    input_sources["deceleration_mps2"] = decel_source
    input_sources["braking_intensity_z"] = z_source
    input_sources["brake_force_split_beta"] = "user" if beta_user is not None else "derived_from_hardware"

    assumptions = [
        "车辆视为刚体，忽略悬架/俯仰变形，制动时轴荷按静态分配比例与质心高度做线性转移。",
        "忽略空气阻力、滚动阻力与旋转质量换算系数对制动需求的贡献，制动力与能量按 F = m·a 与 E = ½·m·v0² 估算。",
        "单次制动从初速度匀减速至静止；制动盘温升按绝热、盘体温度均匀估算，未计对流/辐射散热、局部热斑与连续制动热衰退。",
        "制动器扭矩按简化模型 T = 2·μ_p·(p·A_p)·R_eff，R_eff 取摩擦环中径 (R_o + R_i)/2；未计摩擦系数随温度/速度变化、活塞回位与卡钳刚度。",
        "管路压力按静态理想建立，不含真空/电子助力器；踏板行程按两侧衬块间隙补偿容积 + 管路膨胀容积粗估，不含机构空行程。",
        "回馈计算假设恒定减速度制动过程中回馈持续可用，同时受电机扭矩、电机功率、电池充电功率、稳定性比例上限、驱动轴附着与最低车速阈值（车速不高于阈值时回馈力为 0）约束；能量转换用常数效率。",
        "未建模电池 SOC/温度对充电功率的限制、前后轴制动力再分配（EBD/电子制动混合）与电机/电池动态响应。",
        PARAMETER_NOTE,
    ]
    not_evaluated = [
        "制动距离、制动时间与法规认证判定（如 GB 21670 / ECE R13 附着系数利用曲线、失效工况、驻车制动等）。",
        "ABS/EBD/ESC 控制策略、制动力分配阀匹配、踏板感与助力器选型。",
        "制动器热衰退、连续/赛道工况循环温升、热应力与热疲劳寿命。",
        "摩擦材料磨损、NVH、制动噪声与抖动。",
        "电池低温限充、SOC 窗口、BMS 限功率与回馈扭矩协调（blending）控制。",
        "轮胎附着系数随滑移率/载荷/温度变化与悬架动态非线性。",
    ]

    return {
        "schema": "ev-brake-energy/brake-system/v1",
        "subcommand": "brake-system",
        "title": "制动系统计算（简化工程估算）",
        "inputs": inputs,
        "input_sources": input_sources,
        "defaults_used": defaults_used,
        "parameter_note": PARAMETER_NOTE,
        "results": {
            "operating_point": {
                "braking_intensity_z": z,
                "deceleration_mps2": decel,
                "total_brake_force_N": f_total,
                "front_normal_load_N": n_f,
                "rear_normal_load_N": n_r,
                "gravity_mps2": G_DEFAULT,
            },
            "distribution": {
                "front_static_ratio": w_f,
                "rear_static_ratio": w_r,
                "cg_height_to_wheelbase": k,
                "beta_used": beta,
                "beta_source": beta_source,
                "beta_from_hardware": beta_hw,
                "beta_hardware_front_term": bias_terms["front"],
                "beta_hardware_rear_term": bias_terms["rear"],
                "ideal_front_ratio_at_operating_point": ideal_front_ratio,
                "ideal_front_force_N": ideal_front_force,
                "ideal_rear_force_N": ideal_rear_force,
                "actual_front_force_N": actual_front_force,
                "actual_rear_force_N": actual_rear_force,
                "front_adhesion_utilization": eps_f,
                "rear_adhesion_utilization": eps_r,
                "required_friction_coeff_max": required_mu_max,
                "road_friction_coeff": mu,
                "synchronous_adhesion_coeff": phi0,
                "front_lock_z": front_lock_z,
                "rear_lock_z": rear_lock_z,
                "first_lock_axle": first_lock,
                "adhesion_limited_braking_intensity": z_limit,
                "adhesion_limited_decel_mps2": adhesion_limited_decel,
                "ideal_I_curve": i_curve,
            },
            "brake_hardware": {
                "wheel_radius_m": r_w,
                "front_effective_radius_m": r_eff_f,
                "rear_effective_radius_m": r_eff_r,
                "front_wheel_brake_force_N": f_fw,
                "rear_wheel_brake_force_N": f_rw,
                "front_wheel_torque_Nm": t_fw,
                "rear_wheel_torque_Nm": t_rw,
                "front_caliper_clamp_force_N": clamp_f,
                "rear_caliper_clamp_force_N": clamp_r,
                "front_line_pressure_MPa": p_f_pa / 1e6,
                "rear_line_pressure_MPa": p_r_pa / 1e6,
                "adopted_line_pressure_MPa": p_adopt / 1e6,
                "pressure_mismatch_MPa": pressure_mismatch_mpa,
                "master_cylinder_area_mm2": a_mc_mm2,
                "pedal_force_front_N": pedal_force_f,
                "pedal_force_rear_N": pedal_force_r,
                "pedal_force_N": pedal_force,
                "master_cylinder_stroke_mm": stroke_mc_mm,
                "pedal_travel_mm": pedal_travel_mm,
                "fluid_volume_ml": {
                    "front_axle_ml": v_front_ml,
                    "rear_axle_ml": v_rear_ml,
                    "line_compliance_ml": v_line_ml,
                    "total_ml": v_total_ml,
                },
            },
            "thermal": {
                "kinetic_energy_J": e_kin,
                "kinetic_energy_Wh": e_kin / 3600.0,
                "disc_material": material_key,
                "disc_material_label": DISC_MATERIALS[material_key]["label"],
                "disc_density_kg_m3": rho,
                "disc_specific_heat_j_kgk": cp,
                "disc_initial_temp_c": t_init_c,
                "front_disc_mass_kg": disc_mass_f,
                "rear_disc_mass_kg": disc_mass_r,
                "pure_friction": {
                    "axle_front_energy_J": thermal_pure["front_axle_energy_J"],
                    "axle_rear_energy_J": thermal_pure["rear_axle_energy_J"],
                    "per_front_disc_J": thermal_pure["energy_per_front_disc_J"],
                    "per_rear_disc_J": thermal_pure["energy_per_rear_disc_J"],
                    "front_disc_temp_rise_K": thermal_pure["front_disc_temp_rise_K"],
                    "rear_disc_temp_rise_K": thermal_pure["rear_disc_temp_rise_K"],
                    "front_disc_final_temp_c": thermal_pure["front_disc_final_temp_c"],
                    "rear_disc_final_temp_c": thermal_pure["rear_disc_final_temp_c"],
                },
                "with_regen": {
                    "regen_wheel_energy_J": e_wheel_regen,
                    "residual_friction_energy_J": residual_friction,
                    "axle_front_energy_J": thermal_regen["front_axle_energy_J"],
                    "axle_rear_energy_J": thermal_regen["rear_axle_energy_J"],
                    "per_front_disc_J": thermal_regen["energy_per_front_disc_J"],
                    "per_rear_disc_J": thermal_regen["energy_per_rear_disc_J"],
                    "front_disc_temp_rise_K": thermal_regen["front_disc_temp_rise_K"],
                    "rear_disc_temp_rise_K": thermal_regen["rear_disc_temp_rise_K"],
                    "front_disc_final_temp_c": thermal_regen["front_disc_final_temp_c"],
                    "rear_disc_final_temp_c": thermal_regen["rear_disc_final_temp_c"],
                },
            },
            "regen": {
                "kinetic_energy_J": e_kin,
                "driven_axle": drive_axle,
                "envelope": {
                    "torque_limited_force_N": f_torque_cap,
                    "motor_power_limited_force_at_v0_N": (p_motor_wheel / v0) if v0 > 0 else None,
                    "base_speed_kmh": (p_motor_wheel / f_torque_cap * 3.6) if f_torque_cap > 0 else None,
                    "battery_charge_limited_force_at_v0_N": (p_chg_w / (eta_reg * v0)) if v0 > 0 else None,
                    "stability_fraction_cap_force_N": f_frac_cap,
                    "adhesion_cap_driven_axle_N": f_adh_cap,
                    "regen_min_speed_kmh": v_min_kmh,
                    "regen_min_speed_force_N": 0.0,
                },
                "wheel_regen_energy_J": e_wheel_regen,
                "wheel_regen_energy_Wh": e_wheel_regen / 3600.0,
                "battery_regen_energy_J": e_batt_regen,
                "battery_regen_energy_Wh": e_batt_regen / 3600.0,
                "recovery_ratio_wheel": (e_wheel_regen / e_kin) if e_kin > 0 else 0.0,
                "recovery_ratio_battery": (e_batt_regen / e_kin) if e_kin > 0 else 0.0,
                "peak_wheel_regen_power_kw": peak_regen_power_kw,
                "peak_motor_regen_torque_Nm": peak_regen_motor_torque,
                "friction_residual_energy_J": residual_friction,
                "stopping_distance_m": s_stop,
            },
        },
        "warnings": warnings,
        "assumptions": assumptions,
        "not_evaluated": not_evaluated,
        "disclaimer": DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# lap-energy 计算
# ---------------------------------------------------------------------------
LAP_SPECS = {
    "mass": _spec("整车质量 m", "kg", 1400.0),
    "cd": _spec("空气阻力系数 C_d", "-", 0.32),
    "frontal_area": _spec("迎风面积 A", "m^2", 2.1),
    "air_density": _spec("空气密度 ρ_air", "kg/m^3", 1.225),
    "rolling_coeff": _spec("滚动阻力系数 f_r", "-", 0.015),
    "wheel_radius": _spec("车轮滚动半径 r_w", "m", 0.31),
    "gear_ratio": _spec("总减速比 i_g", "-", 8.0),
    "drivetrain_efficiency": _spec("传动系效率 η_dt", "-", 0.92),
    "motor_efficiency": _spec("电机及逆变器效率 η_m（常数简化）", "-", 0.90),
    "regen_efficiency": _spec("回馈总效率（轮端→电池）η_reg", "-", 0.80),
    "motor_max_torque": _spec("电机峰值扭矩 T_m_max", "N·m", 300.0),
    "motor_max_power": _spec("电机峰值功率 P_m_max", "kW", 120.0),
    "motor_max_speed": _spec("电机最高转速 n_max", "rpm", 12000.0),
    "regen_max_power": _spec("电池侧回馈功率上限 P_reg_max", "kW", 60.0),
    "regen_min_speed": _spec("回馈最低车速阈值 v_min", "km/h", 5.0),
    "battery_capacity": _spec("电池容量 E_bat", "kWh", 50.0),
    "soc_init": _spec("初始 SOC", "%", 80.0),
    "battery_nominal_voltage": _spec("电池标称电压 U_nom", "V", 400.0),
    "rotating_mass_factor": _spec("旋转质量换算系数 δ", "-", 1.05),
    "aux_power": _spec("辅助负载功率 P_aux", "W", 0.0),
    "gravity": _spec("重力加速度 g", "m/s^2", 9.81),
}

LAP_INPUT_ORDER = [
    ("mass_kg", "mass", "kg"),
    ("cd", "cd", "-"),
    ("frontal_area_m2", "frontal_area", "m^2"),
    ("air_density_kg_m3", "air_density", "kg/m^3"),
    ("rolling_coeff", "rolling_coeff", "-"),
    ("wheel_radius_m", "wheel_radius", "m"),
    ("gear_ratio", "gear_ratio", "-"),
    ("drivetrain_efficiency", "drivetrain_efficiency", "-"),
    ("motor_efficiency_constant", "motor_efficiency", "-"),
    ("regen_efficiency_wheel_to_battery", "regen_efficiency", "-"),
    ("motor_max_torque_nm", "motor_max_torque", "N·m"),
    ("motor_max_power_kw", "motor_max_power", "kW"),
    ("motor_max_speed_rpm", "motor_max_speed", "rpm"),
    ("regen_max_power_kw_battery_side", "regen_max_power", "kW"),
    ("regen_min_speed_kmh", "regen_min_speed", "km/h"),
    ("battery_capacity_kwh", "battery_capacity", "kWh"),
    ("soc_initial_pct", "soc_init", "%"),
    ("battery_nominal_voltage_v", "battery_nominal_voltage", "V"),
    ("rotating_mass_factor", "rotating_mass_factor", "-"),
    ("aux_power_w", "aux_power", "W"),
    ("gravity_mps2", "gravity", "m/s^2"),
]

# 内置合成示例工况（仅演示用，不代表真实赛道或车型）
SYNTHETIC_CYCLE_POINTS = [
    (0.0, 0.0),
    (4.0, 60.0),
    (8.0, 60.0),
    (14.0, 100.0),
    (18.0, 100.0),
    (24.0, 50.0),
    (30.0, 50.0),
    (36.0, 0.0),
]


def load_cycle_csv(path_str: str):
    p = Path(path_str)
    if not p.is_file():
        raise InputError(f"找不到工况 CSV 文件：{path_str}")
    try:
        with open(p, "r", encoding="utf-8-sig", newline="") as f:
            raw_rows = [row for row in csv.reader(f) if any((cell or "").strip() for cell in row)]
    except UnicodeDecodeError as exc:
        raise InputError("工况 CSV 不是有效的 UTF-8 文本，请另存为 UTF-8 编码后重试。") from exc
    except OSError as exc:
        raise InputError(f"读取工况 CSV 失败：{exc}") from exc
    if not raw_rows:
        raise InputError("工况 CSV 为空文件。")
    header = [cell.strip().lower() for cell in raw_rows[0]]
    if "time_s" not in header or "speed_kmh" not in header:
        raise InputError("工况 CSV 表头必须包含 time_s 和 speed_kmh 两列（第一行为表头，逗号分隔）。")
    t_idx = header.index("time_s")
    v_idx = header.index("speed_kmh")
    need_cols = max(t_idx, v_idx) + 1
    points = []
    for lineno, row in enumerate(raw_rows[1:], start=2):
        if len(row) < need_cols:
            raise InputError(f"工况 CSV 第 {lineno} 行列数不足，至少需要 {need_cols} 列。")
        try:
            t_val = float(row[t_idx].strip())
            v_val = float(row[v_idx].strip())
        except ValueError:
            raise InputError(f"工况 CSV 第 {lineno} 行包含非数值：time_s 与 speed_kmh 必须为数字。") from None
        if not math.isfinite(t_val) or not math.isfinite(v_val):
            raise InputError(f"工况 CSV 第 {lineno} 行数值不是有限数值。")
        if v_val < 0.0:
            raise InputError(f"工况 CSV 第 {lineno} 行车速为负（{v_val}），车速不得小于 0。")
        if points and t_val <= points[-1][0]:
            raise InputError(
                f"工况 CSV 第 {lineno} 行时间 {t_val} 未严格大于上一时间点 {points[-1][0]}（时间必须严格递增）。"
            )
        points.append((t_val, v_val))
    if len(points) < 2:
        raise InputError("工况 CSV 至少需要 2 个有效数据点才能组成时间区间。")
    return points, p.name


def compute_lap_energy(args: argparse.Namespace) -> dict:
    values, sources, defaults_used = _resolve_params(args, LAP_SPECS)
    _ensure_finite(values, LAP_SPECS)

    mass = values["mass"]
    cd = values["cd"]
    area = values["frontal_area"]
    rho_air = values["air_density"]
    crr = values["rolling_coeff"]
    r_w = values["wheel_radius"]
    gear = values["gear_ratio"]
    eta_dt = values["drivetrain_efficiency"]
    eta_m = values["motor_efficiency"]
    eta_reg = values["regen_efficiency"]
    t_motor_max = values["motor_max_torque"]
    p_motor_max = values["motor_max_power"]
    n_max = values["motor_max_speed"]
    p_reg_max = values["regen_max_power"]
    v_min_kmh = values["regen_min_speed"]
    cap_kwh = values["battery_capacity"]
    soc_init = values["soc_init"]
    u_nom = values["battery_nominal_voltage"]
    delta = values["rotating_mass_factor"]
    p_aux = values["aux_power"]
    g_val = values["gravity"]

    _require(mass > 0, "整车质量（--mass）必须大于 0。")
    _require(cd >= 0, "空气阻力系数（--cd）不能为负。")
    _require(area >= 0, "迎风面积（--frontal-area）不能为负。")
    _require(rho_air > 0, "空气密度（--air-density）必须大于 0。")
    _require(crr >= 0, "滚动阻力系数（--rolling-coeff）不能为负。")
    _require(r_w > 0, "车轮滚动半径（--wheel-radius）必须大于 0。")
    _require(gear > 0, "总减速比（--gear-ratio）必须大于 0。")
    _require_unit_interval("drivetrain-efficiency", "传动系效率", eta_dt)
    _require_unit_interval("motor-efficiency", "电机效率", eta_m)
    _require_unit_interval("regen-efficiency", "回馈总效率", eta_reg)
    _require(t_motor_max > 0, "电机峰值扭矩（--motor-max-torque）必须大于 0。")
    _require(p_motor_max > 0, "电机峰值功率（--motor-max-power）必须大于 0。")
    _require(n_max > 0, "电机最高转速（--motor-max-speed）必须大于 0。")
    _require(p_reg_max >= 0, "回馈功率上限（--regen-max-power）不能为负。")
    _require(v_min_kmh >= 0, "回馈最低车速阈值（--regen-min-speed）不能为负。")
    _require(cap_kwh > 0, "电池容量（--battery-capacity）必须大于 0。")
    _require(0.0 <= soc_init <= 100.0, "初始 SOC（--soc-init）必须在 [0, 100] 范围内。")
    _require(u_nom > 0, "电池标称电压（--battery-nominal-voltage）必须大于 0。")
    _require(delta > 0, "旋转质量换算系数（--rotating-mass-factor）必须大于 0。")
    _require(p_aux >= 0, "辅助负载功率（--aux-power）不能为负。")
    _require(g_val > 0, "重力加速度（--gravity）必须大于 0。")

    warnings = []
    if args.cycle_csv is not None:
        points, csv_name = load_cycle_csv(args.cycle_csv)
        cycle_source = "csv"
        cycle_note = "速度-时间工况来自用户提供的 CSV 文件；相邻点之间按速度线性变化、区间中点力/功率分段积分。"
    else:
        points = list(SYNTHETIC_CYCLE_POINTS)
        csv_name = None
        cycle_source = "synthetic_example"
        cycle_note = "内置合成示例工况（仅用于演示，不代表任何真实赛道、车辆或驾驶循环）。"

    eta_chain = eta_dt * eta_m
    f_torque_cap = t_motor_max * gear * eta_dt / r_w
    p_motor_wheel = p_motor_max * 1000.0 * eta_dt
    p_reg_batt_w = p_reg_max * 1000.0
    v_min_mps = v_min_kmh / 3.6

    segments = []
    total_time_s = 0.0
    distance_m = 0.0
    wheel_traction_wh = 0.0
    wheel_regen_wh = 0.0
    friction_brake_wh = 0.0
    battery_traction_wh = 0.0
    battery_regen_wh = 0.0
    cumulative_wh = 0.0
    max_speed_kmh = max(v for _t, v in points)
    force_violations = []
    speed_violations = []

    for idx in range(len(points) - 1):
        t0, v0_kmh = points[idx]
        t1, v1_kmh = points[idx + 1]
        dt = t1 - t0
        v0 = v0_kmh / 3.6
        v1 = v1_kmh / 3.6
        v_mid = 0.5 * (v0 + v1)
        a = (v1 - v0) / dt
        f_aero = 0.5 * rho_air * cd * area * v_mid * v_mid
        f_roll = crr * mass * g_val if v_mid > 0.0 else 0.0
        f_inertia = delta * mass * a
        f_wheel = f_aero + f_roll + f_inertia
        p_wheel = f_wheel * v_mid
        n_motor = v_mid / r_w * gear * 60.0 / (2.0 * math.pi)
        dist = v_mid * dt

        f_power_cap = (p_motor_wheel / v_mid) if v_mid > 0.0 else float("inf")
        f_capability = min(f_torque_cap, f_power_cap)
        force_ok = f_wheel <= f_capability + 1e-9
        speed_ok = n_motor <= n_max + 1e-9
        if not force_ok:
            force_violations.append({
                "segment": idx + 1,
                "required_force_N": f_wheel,
                "available_force_N": f_capability,
            })
        if not speed_ok:
            speed_violations.append({
                "segment": idx + 1,
                "motor_speed_rpm": n_motor,
                "motor_max_speed_rpm": n_max,
            })

        f_regen = 0.0
        if f_wheel > 0.0:
            motor_torque = f_wheel * r_w / (gear * eta_dt)
            power_battery = p_wheel / eta_chain
            wheel_traction_wh += p_wheel * dt / 3600.0
            battery_traction_wh += (p_wheel / eta_chain) * dt / 3600.0
        else:
            if v_mid >= v_min_mps and v_mid > 0.0 and p_reg_batt_w > 0.0:
                f_power_reg_cap = p_reg_batt_w / (eta_reg * v_mid)
                f_regen_cap = min(f_torque_cap, f_power_reg_cap)
                regen_mag = min(abs(f_wheel), f_regen_cap)
                f_regen = -regen_mag
            else:
                f_regen = 0.0
            p_wheel_regen = f_regen * v_mid
            f_friction = f_wheel - f_regen
            motor_torque = (f_regen * r_w * eta_dt / gear) if f_regen < 0.0 else 0.0
            power_battery = p_wheel_regen * eta_reg
            wheel_regen_wh += (-p_wheel_regen) * dt / 3600.0
            battery_regen_wh += (-power_battery) * dt / 3600.0
            friction_brake_wh += max(0.0, -f_friction * v_mid) * dt / 3600.0

        power_battery_total = power_battery + p_aux
        energy_battery_wh = power_battery_total * dt / 3600.0
        cumulative_wh += energy_battery_wh
        total_time_s += dt
        distance_m += dist
        segments.append({
            "index": idx + 1,
            "t_start_s": t0,
            "t_end_s": t1,
            "dt_s": dt,
            "v_start_kmh": v0_kmh,
            "v_end_kmh": v1_kmh,
            "v_mid_mps": v_mid,
            "v_mid_kmh": v_mid * 3.6,
            "accel_mps2": a,
            "distance_m": dist,
            "f_aero_N": f_aero,
            "f_roll_N": f_roll,
            "f_inertia_N": f_inertia,
            "f_wheel_N": f_wheel,
            "power_wheel_kw": p_wheel / 1000.0,
            "motor_speed_rpm": n_motor,
            "motor_torque_nm": motor_torque,
            "f_regen_N": f_regen,
            "f_friction_brake_N": f_wheel - f_regen,
            "power_battery_kw": power_battery_total / 1000.0,
            "energy_battery_wh": energy_battery_wh,
            "cumulative_energy_battery_wh": cumulative_wh,
            "motor_force_capable": force_ok,
            "motor_speed_capable": speed_ok,
        })

    aux_wh = p_aux * total_time_s / 3600.0
    battery_net_wh = battery_traction_wh - battery_regen_wh + aux_wh
    distance_km = distance_m / 1000.0
    if distance_km > 0.0:
        energy_per_km_wh = battery_net_wh / distance_km
        energy_per_100km_kwh = energy_per_km_wh / 10.0
    else:
        energy_per_km_wh = None
        energy_per_100km_kwh = None
        warnings.append("工况总里程为 0，无法计算 Wh/km 电耗率与续航估算。")

    consumed_kwh = battery_net_wh / 1000.0
    initial_energy_kwh = cap_kwh * soc_init / 100.0
    remaining_kwh = initial_energy_kwh - consumed_kwh
    final_soc_pct = soc_init - (consumed_kwh / cap_kwh) * 100.0
    if final_soc_pct < 0.0:
        warnings.append(
            f"估算终止 SOC 为 {final_soc_pct:.1f}%（低于 0%）：本次工况所需电池能量超过初始可用电量，"
            "请按实际可用容量、SOC 窗口与 BMS 限功率策略复核。"
        )
    if battery_net_wh < 0.0:
        warnings.append("工况电池净电量为负（回馈能量大于驱动耗电），Wh/km 为负表示净回收；该结果对长下坡/强回馈工况敏感。")
    if distance_km > 0.0 and battery_net_wh > 0.0:
        consumption_kwh_per_km = (battery_net_wh / 1000.0) / distance_km
        range_remaining_km = remaining_kwh / consumption_kwh_per_km
        range_full_km = cap_kwh / consumption_kwh_per_km
    else:
        range_remaining_km = None
        range_full_km = None

    if force_violations:
        warnings.append(
            f"{len(force_violations)} 个工况段所需轮端牵引力超过电机扭矩/功率能力上限"
            "（详见 results.capability.force_violations），车辆无法按该工况完整运行，请核对电机参数或工况。"
        )
    if speed_violations:
        warnings.append(
            f"{len(speed_violations)} 个工况段电机转速超过最高转速上限"
            "（详见 results.capability.speed_violations），请核对减速比/轮胎半径/电机最高转速。"
        )

    peak_discharge_kw = max((s["power_battery_kw"] for s in segments), default=0.0)
    peak_discharge_kw = max(0.0, peak_discharge_kw)
    peak_regen_kw = max(0.0, -min((s["power_battery_kw"] for s in segments), default=0.0))
    peak_motor_speed = max((s["motor_speed_rpm"] for s in segments), default=0.0)
    peak_motor_torque = max((abs(s["motor_torque_nm"]) for s in segments), default=0.0)
    peak_wheel_power_kw = max((s["power_wheel_kw"] for s in segments), default=0.0)
    max_accel = max((s["accel_mps2"] for s in segments), default=0.0)
    max_decel = max((0.0, -min((s["accel_mps2"] for s in segments), default=0.0)))

    inputs = {out_key: values[spec_key] for out_key, spec_key, _unit in LAP_INPUT_ORDER}
    inputs["total_traction_efficiency"] = eta_chain
    input_sources = {out_key: sources[spec_key] for out_key, spec_key, _unit in LAP_INPUT_ORDER}
    input_sources["total_traction_efficiency"] = "derived"

    assumptions = [
        "工况相邻数据点之间速度按线性变化、加速度恒定，取区间中点速度计算气动阻力/滚动阻力与轮端功率（中点法分段积分）。",
        "平直路面（无坡度）、无风、单速比减速器；滚动阻力、风阻、传动效率与电机效率均取常数（电机效率为单一常数值，未使用效率 MAP）。",
        "旋转质量换算系数 δ 将车轮/转子等旋转部件惯量等效折算到平动惯性力；车速为零的区间不计风阻与滚动阻力。",
        "驱动时电池功率 = 轮端功率 / (η_dt × η_m)；回馈仅在轮端需求制动力（F_wheel < 0）且车速高于最低回馈车速阈值时生效，受电机峰值扭矩与电池侧回馈功率上限约束，其余制动力由摩擦制动承担。",
        "回馈到电池的能量按轮端回馈能量 × η_reg 折算（η_reg 为轮端到电池的总效率），未建模电池 SOC/温度/低 SOC 限充与 BMS 动态限功率。",
        "辅助负载按恒定功率计入电池耗电；峰值电流按峰值电池功率 / 标称电压线性粗估，未计电池内阻压降、电机控制器限流与母线电压波动。",
        PARAMETER_NOTE,
    ]
    not_evaluated = [
        "圈速/驾驶性仿真、侧向动力学、轮胎滑移与附着极限、制动/驱动稳定性。",
        "电机转矩-转速效率 MAP、弱磁与过载热限制、逆变器/控制器详细损耗。",
        "电池电化学模型、内阻/压降/温升/老化、BMS 限功率与可用 SOC 窗口。",
        "多挡变速器换挡策略、坡度与风速变化、空调等辅助负载详细曲线。",
        "能量回收与摩擦制动协调控制（blending）策略与实际标定。",
        "实车道路/台架测试与法规循环认证。",
    ]

    return {
        "schema": "ev-brake-energy/lap-energy/v1",
        "subcommand": "lap-energy",
        "title": "电动赛车工况能耗仿真（简化工程估算）",
        "inputs": inputs,
        "input_sources": input_sources,
        "defaults_used": defaults_used,
        "parameter_note": PARAMETER_NOTE,
        "cycle": {
            "source": cycle_source,
            "csv_name": csv_name,
            "point_count": len(points),
            "segment_count": len(segments),
            "duration_s": total_time_s,
            "distance_m": distance_m,
            "distance_km": distance_km,
            "max_speed_kmh": max_speed_kmh,
            "average_speed_kmh": (distance_m / total_time_s * 3.6) if total_time_s > 0 else None,
            "note": cycle_note,
            "synthetic_points": [
                {"time_s": t, "speed_kmh": v} for t, v in points
            ] if cycle_source == "synthetic_example" else None,
        },
        "results": {
            "energy": {
                "wheel_traction_energy_Wh": wheel_traction_wh,
                "wheel_regen_energy_Wh": wheel_regen_wh,
                "wheel_friction_brake_energy_Wh": friction_brake_wh,
                "battery_traction_energy_Wh": battery_traction_wh,
                "battery_regen_energy_Wh": battery_regen_wh,
                "aux_energy_Wh": aux_wh,
                "battery_net_energy_Wh": battery_net_wh,
                "energy_per_km_Wh": energy_per_km_wh,
                "energy_per_100km_kWh": energy_per_100km_kwh,
            },
            "battery": {
                "capacity_kwh": cap_kwh,
                "soc_initial_pct": soc_init,
                "soc_final_pct": final_soc_pct,
                "soc_delta_pct": final_soc_pct - soc_init,
                "energy_consumed_kwh": consumed_kwh,
                "initial_available_energy_kwh": initial_energy_kwh,
                "remaining_energy_kwh": remaining_kwh,
                "estimated_range_remaining_km": range_remaining_km,
                "estimated_range_full_km": range_full_km,
                "soc_model": "linear_capacity",
            },
            "peaks": {
                "peak_battery_discharge_power_kw": peak_discharge_kw,
                "peak_battery_regen_power_kw": peak_regen_kw,
                "peak_battery_discharge_current_a": peak_discharge_kw * 1000.0 / u_nom,
                "peak_battery_regen_current_a": peak_regen_kw * 1000.0 / u_nom,
                "peak_wheel_power_kw": peak_wheel_power_kw,
                "peak_motor_speed_rpm": peak_motor_speed,
                "peak_motor_torque_nm": peak_motor_torque,
                "max_accel_mps2": max_accel,
                "max_decel_mps2": max_decel,
                "current_estimation_method": "peak_battery_power / nominal_voltage",
            },
            "capability": {
                "motor_torque_limit_wheel_force_N": f_torque_cap,
                "motor_power_limit_kw": p_motor_max,
                "segments_exceeding_motor_force": len(force_violations),
                "segments_exceeding_motor_speed": len(speed_violations),
                "motor_capability_ok": not force_violations and not speed_violations,
                "force_violations": force_violations,
                "speed_violations": speed_violations,
            },
            "segments": segments,
        },
        "warnings": warnings,
        "assumptions": assumptions,
        "not_evaluated": not_evaluated,
        "disclaimer": DISCLAIMER,
    }


# ---------------------------------------------------------------------------
# Markdown 渲染
# ---------------------------------------------------------------------------
def _fmt(value, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, str):
        return value
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        return str(value)
    if value != 0.0 and (abs(value) >= 1e6 or abs(value) < 1e-4):
        return f"{value:.{digits}e}"
    return f"{value:.{digits}f}"


def _source_label(src: str) -> str:
    return {
        "user": "用户输入",
        "default_example": "默认示例值",
        "derived": "推导值",
        "derived_from_decel": "由 --decel 推导",
        "derived_from_z": "由 --z 推导",
        "derived_from_hardware": "由硬件参数推导",
        "hardware_derived": "由硬件参数推导",
        "derived_from_decel": "由 --decel 推导",
        "derived_from_z": "由 --z 推导",
    }.get(src, src)


def _defaults_line(defaults_used: list) -> str:
    if not defaults_used:
        return "无（所有参数均由命令行显式给出）。"
    parts = []
    for item in defaults_used:
        unit = item.get("unit") or ""
        parts.append(f"`{item['parameter']}={item['value']} {unit}`" if unit and unit != "-" else f"`{item['parameter']}={item['value']}`")
    return "、".join(parts)


def _render_common_tail(data: dict) -> list:
    lines = []
    lines.append("## 警告")
    lines.append("")
    if data["warnings"]:
        for w in data["warnings"]:
            lines.append(f"- {w}")
    else:
        lines.append("- 无")
    lines.append("")
    lines.append("## 假设与简化")
    lines.append("")
    for item in data["assumptions"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 未评估项")
    lines.append("")
    for item in data["not_evaluated"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 免责声明")
    lines.append("")
    lines.append(data["disclaimer"])
    lines.append("")
    return lines


def render_brake_md(data: dict) -> str:
    inputs = data["inputs"]
    sources = data["input_sources"]
    res = data["results"]
    op = res["operating_point"]
    dist = res["distribution"]
    hw = res["brake_hardware"]
    th = res["thermal"]
    rg = res["regen"]
    lines = [
        "# 制动系统计算（brake-system）",
        "",
        "> 简化工程估算，不替代实车试验、法规认证或最终制动安全认证。",
        "",
        "## 输入参数回显",
        "",
        "| 参数 | 值 | 单位 | 来源 |",
        "|---|---|---|---|",
    ]
    for out_key, _spec_key, unit in BRAKE_INPUT_ORDER:
        lines.append(f"| `{out_key}` | {_fmt(inputs[out_key])} | {unit} | {_source_label(sources[out_key])} |")
    lines.append("")
    lines.append(f"**默认示例值**：{_defaults_line(data['defaults_used'])}")
    lines.append("")
    lines.append(PARAMETER_NOTE)
    lines.append("")
    lines.append("## 1. 制动力分配与附着")
    lines.append("")
    lines.append(f"- 制动强度 z = {_fmt(op['braking_intensity_z'])}，减速度 a = {_fmt(op['deceleration_mps2'])} m/s²，总制动力需求 F = {_fmt(op['total_brake_force_N'], 2)} N")
    lines.append(f"- 静态前/后轴荷比例：{_fmt(dist['front_static_ratio'])} / {_fmt(dist['rear_static_ratio'])}；质心高度/轴距 k = h_g/L = {_fmt(dist['cg_height_to_wheelbase'], 4)}")
    lines.append(f"- 实际制动力分配系数 β = {_fmt(dist['beta_used'], 4)}（来源：{_source_label(dist['beta_source'])}）；按制动器硬件推导 β_hw = {_fmt(dist['beta_from_hardware'], 4)}")
    lines.append(f"- 理想 I 曲线工况点：前轴占比 {_fmt(dist['ideal_front_ratio_at_operating_point'], 4)}，前制动力 {_fmt(dist['ideal_front_force_N'], 2)} N，后制动力 {_fmt(dist['ideal_rear_force_N'], 2)} N")
    lines.append(f"- 实际 β 线：前制动力 {_fmt(dist['actual_front_force_N'], 2)} N，后制动力 {_fmt(dist['actual_rear_force_N'], 2)} N")
    lines.append(f"- 制动时法向载荷：前轴 {_fmt(op['front_normal_load_N'], 2)} N，后轴 {_fmt(op['rear_normal_load_N'], 2)} N")
    lines.append(f"- 利用附着系数：前 {_fmt(dist['front_adhesion_utilization'])}，后 {_fmt(dist['rear_adhesion_utilization'])}（路面 μ = {_fmt(dist['road_friction_coeff'])}，需求最大 {_fmt(dist['required_friction_coeff_max'])}）")
    lines.append(f"- 同步附着系数 φ0 = {_fmt(dist['synchronous_adhesion_coeff'])}")
    lines.append(f"- 抱死顺序：{dist['first_lock_axle']}（前轴抱死 z = {_fmt(dist['front_lock_z'])}，后轴抱死 z = {_fmt(dist['rear_lock_z'])}）；附着受限制动强度 z_lim = {_fmt(dist['adhesion_limited_braking_intensity'])}，对应减速度 {_fmt(dist['adhesion_limited_decel_mps2'], 2)} m/s²")
    lines.append("")
    lines.append("### 理想 I 曲线与实际 β 线对比（z = 0.1~1.0 采样）")
    lines.append("")
    lines.append("| z | a (m/s²) | 理想前轴分配比例 | 理想前制动力 (N) | 理想后制动力 (N) | 实际前制动力 (N) | 实际后制动力 (N) |")
    lines.append("|---|---|---|---|---|---|---|")
    for row in dist["ideal_I_curve"]:
        lines.append(
            f"| {_fmt(row['z'], 1)} | {_fmt(row['a_mps2'], 3)} | {_fmt(row['ideal_front_ratio'], 4)} | "
            f"{_fmt(row['ideal_front_force_N'], 1)} | {_fmt(row['ideal_rear_force_N'], 1)} | "
            f"{_fmt(row['actual_front_force_N'], 1)} | {_fmt(row['actual_rear_force_N'], 1)} |"
        )
    lines += [
        "",
        "## 2. 制动器扭矩、管路压力与踏板估算",
        "",
        "| 项目 | 前轴 | 后轴 | 单位 |",
        "|---|---|---|---|",
        f"| 单轮制动力 | {_fmt(hw['front_wheel_brake_force_N'], 2)} | {_fmt(hw['rear_wheel_brake_force_N'], 2)} | N |",
        f"| 单轮制动器扭矩需求 | {_fmt(hw['front_wheel_torque_Nm'], 2)} | {_fmt(hw['rear_wheel_torque_Nm'], 2)} | N·m |",
        f"| 有效摩擦半径 R_eff | {_fmt(hw['front_effective_radius_m'], 4)} | {_fmt(hw['rear_effective_radius_m'], 4)} | m |",
        f"| 单钳夹紧力 | {_fmt(hw['front_caliper_clamp_force_N'], 2)} | {_fmt(hw['rear_caliper_clamp_force_N'], 2)} | N |",
        f"| 所需管路压力 | {_fmt(hw['front_line_pressure_MPa'])} | {_fmt(hw['rear_line_pressure_MPa'])} | MPa |",
        f"| 对应踏板力（不含助力器） | {_fmt(hw['pedal_force_front_N'], 2)} | {_fmt(hw['pedal_force_rear_N'], 2)} | N |",
        "",
        f"- 采用管路压力 = {_fmt(hw['adopted_line_pressure_MPa'])} MPa（前后压差 {_fmt(hw['pressure_mismatch_MPa'], 4)} MPa），对应踏板力 = {_fmt(hw['pedal_force_N'], 2)} N",
        f"- 主缸面积 = {_fmt(hw['master_cylinder_area_mm2'], 2)} mm²；单次制动液需求量：前轴 {_fmt(hw['fluid_volume_ml']['front_axle_ml'], 3)} mL + 后轴 {_fmt(hw['fluid_volume_ml']['rear_axle_ml'], 3)} mL + 管路 {_fmt(hw['fluid_volume_ml']['line_compliance_ml'], 3)} mL = {_fmt(hw['fluid_volume_ml']['total_ml'], 3)} mL",
        f"- 主缸行程粗估 = {_fmt(hw['master_cylinder_stroke_mm'], 2)} mm；踏板行程粗估 = {_fmt(hw['pedal_travel_mm'], 2)} mm（= 踏板杠杆比 × 主缸行程）",
        "",
        "## 3. 制动器热负荷（单次制动）",
        "",
        f"- 单次制动动能 E_k = ½·m·v0² = {_fmt(th['kinetic_energy_J'], 1)} J（{_fmt(th['kinetic_energy_Wh'], 2)} Wh）",
        f"- 制动盘材料：{th['disc_material_label']}（{th['disc_material']}，密度 {_fmt(th['disc_density_kg_m3'], 0)} kg/m³，比热 {_fmt(th['disc_specific_heat_j_kgk'], 0)} J/(kg·K)）；盘质量：前 {_fmt(th['front_disc_mass_kg'], 3)} kg / 后 {_fmt(th['rear_disc_mass_kg'], 3)} kg；初始温度 {_fmt(th['disc_initial_temp_c'], 1)} °C",
        "",
        "| 工况 | 前轴能量 (J) | 后轴能量 (J) | 单前盘能量 (J) | 单后盘能量 (J) | 前盘温升 (K) | 后盘温升 (K) | 前盘终温 (°C) | 后盘终温 (°C) |",
        "|---|---|---|---|---|---|---|---|---|",
        f"| 纯摩擦制动（无回馈） | {_fmt(th['pure_friction']['axle_front_energy_J'], 1)} | {_fmt(th['pure_friction']['axle_rear_energy_J'], 1)} | {_fmt(th['pure_friction']['per_front_disc_J'], 1)} | {_fmt(th['pure_friction']['per_rear_disc_J'], 1)} | {_fmt(th['pure_friction']['front_disc_temp_rise_K'], 2)} | {_fmt(th['pure_friction']['rear_disc_temp_rise_K'], 2)} | {_fmt(th['pure_friction']['front_disc_final_temp_c'], 2)} | {_fmt(th['pure_friction']['rear_disc_final_temp_c'], 2)} |",
        f"| 含回馈（剩余摩擦能量按 β 分配） | {_fmt(th['with_regen']['axle_front_energy_J'], 1)} | {_fmt(th['with_regen']['axle_rear_energy_J'], 1)} | {_fmt(th['with_regen']['per_front_disc_J'], 1)} | {_fmt(th['with_regen']['per_rear_disc_J'], 1)} | {_fmt(th['with_regen']['front_disc_temp_rise_K'], 2)} | {_fmt(th['with_regen']['rear_disc_temp_rise_K'], 2)} | {_fmt(th['with_regen']['front_disc_final_temp_c'], 2)} | {_fmt(th['with_regen']['rear_disc_final_temp_c'], 2)} |",
        "",
        "## 4. 能量回收边界与可回收能量",
        "",
        f"- 驱动轴：{rg['driven_axle']}；回馈边界（轮端力上限）：扭矩限值 {_fmt(rg['envelope']['torque_limited_force_N'], 1)} N；电机功率限值@v0 {_fmt(rg['envelope']['motor_power_limited_force_at_v0_N'], 1)} N；基速 {_fmt(rg['envelope']['base_speed_kmh'], 1)} km/h；电池充电功率限值@v0 {_fmt(rg['envelope']['battery_charge_limited_force_at_v0_N'], 1)} N",
        f"- 其他边界：稳定性比例上限 {_fmt(rg['envelope']['stability_fraction_cap_force_N'], 1)} N；驱动轴附着上限 {_fmt(rg['envelope']['adhesion_cap_driven_axle_N'], 1)} N；最低回馈车速 {_fmt(rg['envelope']['regen_min_speed_kmh'], 1)} km/h（车速不高于该阈值时回馈力为 0）",
        f"- 可回收能量（轮端机械能）：{_fmt(rg['wheel_regen_energy_J'], 1)} J（{_fmt(rg['wheel_regen_energy_Wh'], 2)} Wh），占单次制动动能 {_fmt(rg['recovery_ratio_wheel'] * 100.0, 2)}%",
        f"- 可回收能量（电池侧，× η_reg）：{_fmt(rg['battery_regen_energy_J'], 1)} J（{_fmt(rg['battery_regen_energy_Wh'], 2)} Wh），占单次制动动能 {_fmt(rg['recovery_ratio_battery'] * 100.0, 2)}%",
        f"- 峰值轮端回馈功率 {_fmt(rg['peak_wheel_regen_power_kw'], 2)} kW，对应电机回馈扭矩约 {_fmt(rg['peak_motor_regen_torque_Nm'], 2)} N·m；扣除回馈后的摩擦制动能量 {_fmt(rg['friction_residual_energy_J'], 1)} J",
        "",
    ]
    lines += _render_common_tail(data)
    return "\n".join(lines).rstrip() + "\n"


def render_lap_md(data: dict) -> str:
    inputs = data["inputs"]
    sources = data["input_sources"]
    cycle = data["cycle"]
    res = data["results"]
    en = res["energy"]
    bat = res["battery"]
    peaks = res["peaks"]
    cap = res["capability"]
    segs = res["segments"]
    lines = [
        "# 电动赛车工况能耗仿真（lap-energy）",
        "",
        "> 简化工程估算，不替代实车试验、标准循环认证或最终选型决策。",
        "",
        "## 工况说明",
        "",
    ]
    if cycle["source"] == "synthetic_example":
        lines.append(f"- 工况来源：**内置合成示例工况（仅演示用，不代表任何真实赛道/车型/驾驶循环）**")
    else:
        lines.append(f"- 工况来源：CSV 文件 `{cycle['csv_name']}`")
    lines.append(f"- {cycle['note']}")
    lines.append(f"- 数据点 {cycle['point_count']} 个，时间段 {cycle['segment_count']} 段，总时长 {_fmt(cycle['duration_s'], 2)} s，总里程 {_fmt(cycle['distance_km'], 4)} km，最高车速 {_fmt(cycle['max_speed_kmh'], 1)} km/h，平均车速 {_fmt(cycle['average_speed_kmh'], 2)} km/h")
    lines.append("")
    lines.append("## 输入参数回显")
    lines.append("")
    lines.append("| 参数 | 值 | 单位 | 来源 |")
    lines.append("|---|---|---|---|")
    for out_key, _spec_key, unit in LAP_INPUT_ORDER:
        lines.append(f"| `{out_key}` | {_fmt(inputs[out_key])} | {unit} | {_source_label(sources[out_key])} |")
    lines.append(f"| `total_traction_efficiency` | {_fmt(inputs['total_traction_efficiency'])} | - | 推导值 |")
    lines.append("")
    lines.append(f"**默认示例值**：{_defaults_line(data['defaults_used'])}")
    lines.append("")
    lines.append(PARAMETER_NOTE)
    lines.append("")
    lines += [
        "## 1. 能量与电耗",
        "",
        f"- 轮端驱动能量：{_fmt(en['wheel_traction_energy_Wh'], 3)} Wh；轮端回馈能量：{_fmt(en['wheel_regen_energy_Wh'], 3)} Wh；摩擦制动能量：{_fmt(en['wheel_friction_brake_energy_Wh'], 3)} Wh",
        f"- 电池侧：驱动耗电 {_fmt(en['battery_traction_energy_Wh'], 3)} Wh，回馈回收 {_fmt(en['battery_regen_energy_Wh'], 3)} Wh，辅助负载 {_fmt(en['aux_energy_Wh'], 3)} Wh",
        f"- **电池净能耗：{_fmt(en['battery_net_energy_Wh'], 3)} Wh**",
        f"- 电耗率：{_fmt(en['energy_per_km_Wh'], 3)} Wh/km，{_fmt(en['energy_per_100km_kWh'], 3)} kWh/100km",
        "",
        "## 2. 电池电量与续航估算",
        "",
        f"- 电池容量 {_fmt(bat['capacity_kwh'], 2)} kWh，初始 SOC {_fmt(bat['soc_initial_pct'], 1)}%（可用 {_fmt(bat['initial_available_energy_kwh'], 3)} kWh）",
        f"- 本次工况消耗 {_fmt(bat['energy_consumed_kwh'], 4)} kWh，估算终止 SOC {_fmt(bat['soc_final_pct'], 2)}%（变化 {_fmt(bat['soc_delta_pct'], 2)}%），剩余电量 {_fmt(bat['remaining_energy_kwh'], 3)} kWh",
        f"- 剩余电量对应续航（按本工况电耗率）：{_fmt(bat['estimated_range_remaining_km'], 2)} km；满电对应续航：{_fmt(bat['estimated_range_full_km'], 2)} km",
        "",
        "## 3. 峰值与电机能力校核",
        "",
        f"- 峰值电池放电功率 {_fmt(peaks['peak_battery_discharge_power_kw'], 2)} kW（按标称电压 {_fmt(inputs['battery_nominal_voltage_v'], 1)} V 粗估电流 {_fmt(peaks['peak_battery_discharge_current_a'], 1)} A）",
        f"- 峰值电池回馈功率 {_fmt(peaks['peak_battery_regen_power_kw'], 2)} kW（粗估回馈电流 {_fmt(peaks['peak_battery_regen_current_a'], 1)} A）",
        f"- 峰值轮端功率 {_fmt(peaks['peak_wheel_power_kw'], 2)} kW；峰值电机转速 {_fmt(peaks['peak_motor_speed_rpm'], 1)} rpm；峰值电机转矩（绝对值）{_fmt(peaks['peak_motor_torque_nm'], 2)} N·m",
        f"- 最大加速度 {_fmt(peaks['max_accel_mps2'], 3)} m/s²；最大减速度 {_fmt(peaks['max_decel_mps2'], 3)} m/s²",
        f"- 电机能力校核：扭矩限值对应轮端力 {_fmt(cap['motor_torque_limit_wheel_force_N'], 1)} N，电机功率上限 {_fmt(cap['motor_power_limit_kw'], 1)} kW；超轮端力需求段数 {cap['segments_exceeding_motor_force']}，超转速段数 {cap['segments_exceeding_motor_speed']}，结论：{'满足' if cap['motor_capability_ok'] else '存在超限'}",
        "",
        "## 4. 逐段结果",
        "",
    ]
    if len(segs) <= 60:
        show_idx = list(range(len(segs)))
        truncated = False
    else:
        show_idx = list(range(30)) + list(range(len(segs) - 10, len(segs)))
        truncated = True
    lines.append("| 段 | 时间 (s) | 车速 (km/h) | a (m/s²) | F_aero (N) | F_roll (N) | F_inertia (N) | F_wheel (N) | P_wheel (kW) | n_motor (rpm) | T_motor (N·m) | P_batt (kW) | E_batt (Wh) |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for pos in show_idx:
        s = segs[pos]
        if truncated and pos == 30:
            lines.append("| … | … | … | … | … | … | … | … | … | … | … | … | … |")
        lines.append(
            f"| {s['index']} | {_fmt(s['t_start_s'], 1)}–{_fmt(s['t_end_s'], 1)} | {_fmt(s['v_start_kmh'], 1)}→{_fmt(s['v_end_kmh'], 1)} | "
            f"{_fmt(s['accel_mps2'], 3)} | {_fmt(s['f_aero_N'], 2)} | {_fmt(s['f_roll_N'], 2)} | {_fmt(s['f_inertia_N'], 2)} | "
            f"{_fmt(s['f_wheel_N'], 2)} | {_fmt(s['power_wheel_kw'], 3)} | {_fmt(s['motor_speed_rpm'], 1)} | "
            f"{_fmt(s['motor_torque_nm'], 2)} | {_fmt(s['power_battery_kw'], 3)} | {_fmt(s['energy_battery_wh'], 4)} |"
        )
    if truncated:
        lines.append("")
        lines.append(f"> 共 {len(segs)} 段，Markdown 仅展示前 30 段与后 10 段；完整逐段数据见 `--out-json` / `--json` 输出。")
    lines.append("")
    lines += _render_common_tail(data)
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _add_common_output_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="标准输出改为 JSON（默认标准输出为 Markdown）")
    parser.add_argument("--out-json", metavar="PATH", default=None, help="把完整结果写入 JSON 文件（UTF-8）")
    parser.add_argument("--out-md", metavar="PATH", default=None, help="把 Markdown 报告写入文件（UTF-8）")
    parser.add_argument("--quiet", action="store_true", help="不向标准输出打印内容（仍可配合 --out-json/--out-md 写文件）")


def build_parser() -> argparse.ArgumentParser:
    parser = ChineseArgumentParser(
        prog="ev_calc.py",
        description="电动车制动与工况能耗计算（纯公式简化工程估算，纯 Python 标准库）。",
        epilog="退出码：0=成功；2=参数/输入/CSV/文件读写错误（中文报错到 stderr）。结果不替代实车试验或标准认证。",
    )
    sub = parser.add_subparsers(
        dest="command", required=True, title="子命令", parser_class=ChineseArgumentParser,
    )

    pb = sub.add_parser(
        "brake-system",
        help="制动系统计算：制动力分配（I 曲线/β 线）、同步附着系数、制动器/踏板/温升、能量回收边界",
        description="制动系统计算（简化工程估算）。所有参数均有示例默认值，未显式指定的参数会在输出中回显为默认示例值。",
    )
    pb.add_argument("--mass", type=float, default=None, help="整车质量，kg（默认示例 1500）")
    pb.add_argument("--wheelbase", type=float, default=None, help="轴距，m（默认示例 2.70）")
    pb.add_argument("--cg-height", dest="cg_height", type=float, default=None, help="质心高度，m（默认示例 0.50）")
    pb.add_argument("--front-static-ratio", dest="front_static_ratio", type=float, default=None, help="前轴静态轴荷分配比例，(0,1)（默认示例 0.56）")
    pb.add_argument("--mu", dest="road_friction", type=float, default=None, help="路面附着系数（默认示例 0.90）")
    pb.add_argument("--v0", dest="initial_speed", type=float, default=None, help="制动初速度，km/h（默认示例 100）")
    pb.add_argument("--decel", type=float, default=None, help="制动减速度，m/s²（默认示例 6.5；与 --z 互斥）")
    pb.add_argument("--z", dest="z", type=float, default=None, help="制动强度 z = a/g，无量纲（与 --decel 互斥）")
    pb.add_argument("--wheel-radius", dest="wheel_radius", type=float, default=None, help="车轮滚动半径，m（默认示例 0.32）")
    pb.add_argument("--brake-force-split", dest="brake_force_split", type=float, default=None, help="实际制动力分配系数 β（可选；省略时按制动器硬件参数推导）")
    pb.add_argument("--pedal-ratio", dest="pedal_ratio", type=float, default=None, help="踏板杠杆比（默认示例 4.0）")
    pb.add_argument("--linkage-efficiency", dest="linkage_efficiency", type=float, default=None, help="踏板/推杆机构效率，(0,1]（默认示例 0.85）")
    pb.add_argument("--master-cylinder-diameter", dest="master_cylinder_diameter", type=float, default=None, help="主缸直径，mm（默认示例 22）")
    pb.add_argument("--front-piston-area", dest="front_piston_area", type=float, default=None, help="前制动钳单侧活塞总面积，cm²（默认示例 25）")
    pb.add_argument("--rear-piston-area", dest="rear_piston_area", type=float, default=None, help="后制动钳单侧活塞总面积，cm²（默认示例 14）")
    pb.add_argument("--pad-friction-coeff", dest="pad_friction", type=float, default=None, help="制动衬块摩擦系数（默认示例 0.38）")
    pb.add_argument("--front-disc-diameter", dest="front_disc_diameter", type=float, default=None, help="前制动盘外径，mm（默认示例 280）")
    pb.add_argument("--rear-disc-diameter", dest="rear_disc_diameter", type=float, default=None, help="后制动盘外径，mm（默认示例 240）")
    pb.add_argument("--pad-height", dest="pad_height", type=float, default=None, help="摩擦衬块径向高度，mm（默认示例 45）")
    pb.add_argument("--front-disc-thickness", dest="front_disc_thickness", type=float, default=None, help="前制动盘厚度，mm（默认示例 28）")
    pb.add_argument("--rear-disc-thickness", dest="rear_disc_thickness", type=float, default=None, help="后制动盘厚度，mm（默认示例 22）")
    pb.add_argument("--pad-clearance", dest="pad_clearance", type=float, default=None, help="单侧衬块-制动盘间隙，mm（默认示例 0.15）")
    pb.add_argument("--line-compliance-volume", dest="line_compliance", type=float, default=None, help="管路膨胀等效容积，mL（默认示例 1.0）")
    pb.add_argument("--disc-material", dest="disc_material", choices=["cast_iron", "steel", "carbon_ceramic"], default=None, help="制动盘材料（默认示例 cast_iron：密度 7200、比热 500）")
    pb.add_argument("--disc-initial-temp", dest="disc_initial_temp", type=float, default=None, help="制动盘初始温度，°C（默认示例 25）")
    pb.add_argument("--motor-max-power", dest="motor_max_power", type=float, default=None, help="电机峰值功率，kW（默认示例 60）")
    pb.add_argument("--motor-max-torque", dest="motor_max_torque", type=float, default=None, help="电机峰值扭矩，N·m（默认示例 300）")
    pb.add_argument("--regen-ratio", dest="regen_ratio", type=float, default=None, help="回馈传动比（默认示例 8.0）")
    pb.add_argument("--drivetrain-efficiency", dest="drivetrain_efficiency", type=float, default=None, help="传动系效率，(0,1]（默认示例 0.92）")
    pb.add_argument("--regen-eff", dest="regen_efficiency", type=float, default=None, help="回馈总效率（轮端→电池），(0,1]（默认示例 0.75）")
    pb.add_argument("--battery-charge-power-max", dest="battery_charge_power_max", type=float, default=None, help="电池允许充电功率（电池侧），kW（默认示例 40）")
    pb.add_argument("--regen-max-fraction", dest="regen_max_fraction", type=float, default=None, help="回馈占整车制动力需求最大比例，[0,1]（默认示例 0.70）")
    pb.add_argument("--drive-axle", dest="drive_axle", choices=["front", "rear"], default=None, help="驱动轴（默认示例 rear）")
    pb.add_argument("--regen-min-speed", dest="regen_min_speed", type=float, default=None, help="回馈最低车速阈值，km/h（默认示例 5）")
    _add_common_output_args(pb)

    pl = sub.add_parser(
        "lap-energy",
        help="电动赛车工况能耗仿真：逐段轮端力/功率、电机工作点、电池能耗、回馈、续航与峰值提示",
        description="电动赛车工况能耗仿真（简化工程估算）。省略 --cycle-csv 时使用内置合成示例工况（会明确标注为示例）。",
    )
    pl.add_argument("--cycle-csv", dest="cycle_csv", default=None, metavar="PATH", help="速度-时间工况 CSV（表头必须含 time_s 和 speed_kmh，时间严格递增、速度非负）；省略时用内置合成示例工况")
    pl.add_argument("--mass", type=float, default=None, help="整车质量，kg（默认示例 1400）")
    pl.add_argument("--cd", type=float, default=None, help="空气阻力系数（默认示例 0.32）")
    pl.add_argument("--frontal-area", dest="frontal_area", type=float, default=None, help="迎风面积，m²（默认示例 2.1）")
    pl.add_argument("--air-density", dest="air_density", type=float, default=None, help="空气密度，kg/m³（默认示例 1.225）")
    pl.add_argument("--rolling-coeff", dest="rolling_coeff", type=float, default=None, help="滚动阻力系数（默认示例 0.015）")
    pl.add_argument("--wheel-radius", dest="wheel_radius", type=float, default=None, help="车轮滚动半径，m（默认示例 0.31）")
    pl.add_argument("--gear-ratio", dest="gear_ratio", type=float, default=None, help="总减速比（默认示例 8.0）")
    pl.add_argument("--drivetrain-efficiency", dest="drivetrain_efficiency", type=float, default=None, help="传动系效率，(0,1]（默认示例 0.92）")
    pl.add_argument("--motor-efficiency", dest="motor_efficiency", type=float, default=None, help="电机及逆变器效率（常数简化输入），(0,1]（默认示例 0.90）")
    pl.add_argument("--regen-efficiency", dest="regen_efficiency", type=float, default=None, help="回馈总效率（轮端→电池），(0,1]（默认示例 0.80）")
    pl.add_argument("--motor-max-torque", dest="motor_max_torque", type=float, default=None, help="电机峰值扭矩，N·m（默认示例 300）")
    pl.add_argument("--motor-max-power", dest="motor_max_power", type=float, default=None, help="电机峰值功率，kW（默认示例 120）")
    pl.add_argument("--motor-max-speed", dest="motor_max_speed", type=float, default=None, help="电机最高转速，rpm（默认示例 12000）")
    pl.add_argument("--regen-max-power", dest="regen_max_power", type=float, default=None, help="电池侧回馈功率上限，kW（默认示例 60）")
    pl.add_argument("--regen-min-speed", dest="regen_min_speed", type=float, default=None, help="回馈最低车速阈值，km/h（默认示例 5）")
    pl.add_argument("--battery-capacity", dest="battery_capacity", type=float, default=None, help="电池容量，kWh（默认示例 50）")
    pl.add_argument("--soc-init", dest="soc_init", type=float, default=None, help="初始 SOC，百分比（默认示例 80）")
    pl.add_argument("--battery-nominal-voltage", dest="battery_nominal_voltage", type=float, default=None, help="电池标称电压，V（默认示例 400）")
    pl.add_argument("--rotating-mass-factor", dest="rotating_mass_factor", type=float, default=None, help="旋转质量换算系数 δ（默认示例 1.05）")
    pl.add_argument("--aux-power", dest="aux_power", type=float, default=None, help="辅助负载功率，W（默认示例 0）")
    pl.add_argument("--gravity", dest="gravity", type=float, default=None, help="重力加速度，m/s²（默认示例 9.81）")
    _add_common_output_args(pl)
    return parser


def _write_text(path_str: str, content: str) -> None:
    p = Path(path_str)
    try:
        if p.parent and str(p.parent) not in ("", "."):
            p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
    except OSError as exc:
        raise InputError(f"写入输出文件失败（{path_str}）：{exc}") from exc


def emit_outputs(result: dict, markdown: str, args: argparse.Namespace) -> None:
    if args.out_json:
        _write_text(args.out_json, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    if args.out_md:
        _write_text(args.out_md, markdown if markdown.endswith("\n") else markdown + "\n")
    if not args.quiet:
        text = json.dumps(result, ensure_ascii=False, indent=2) + "\n" if args.json else markdown
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def main(argv=None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "brake-system":
            result = compute_brake_system(args)
            markdown = render_brake_md(result)
        elif args.command == "lap-energy":
            result = compute_lap_energy(args)
            markdown = render_lap_md(result)
        else:
            raise InputError(f"未知子命令：{args.command}")
        emit_outputs(result, markdown, args)
    except InputError as exc:
        sys.stderr.write(f"输入错误：{exc}\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
