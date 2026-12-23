"""What the fields of Orca's presets mean, as far as only its source says it.

Copied from Orca 2.5.3 (src/libslic3r/PrintConfig.cpp at the tag v2.5.3), so
compare them again when Orca is upgraded. A field missing from PER_NOZZLE
makes status show a difference that is none. One missing from
FILAMENT_OVERRIDES can also hide one: its nil then counts as inherited.
"""

# Filament values that take the place of one of the printer's. Here nil means
# that the printer's value holds, and that is also what they are when no
# preset sets them. In every other value nil means the inherited one.
# From is_filament_extruder_override_key.
FILAMENT_OVERRIDES = frozenset({
    "filament_retraction_length", "filament_z_hop", "filament_z_hop_types", "filament_retract_lift_above",
    "filament_retract_lift_below", "filament_retract_lift_enforce", "filament_retraction_speed",
    "filament_deretraction_speed", "filament_retract_restart_extra", "filament_retraction_minimum_travel",
    "filament_retract_length_toolchange", "filament_retract_restart_extra_toolchange", "filament_wipe_distance",
    "filament_retract_when_changing_layer", "filament_wipe", "filament_retract_before_wipe",
    "filament_retract_after_wipe", "filament_long_retractions_when_cut", "filament_retraction_distances_when_cut",
    "filament_retract_length_nc", "filament_ironing_flow", "filament_ironing_spacing", "filament_ironing_inset",
    "filament_ironing_speed"})

# The field that lists the nozzle types a preset holds a value for.
NOZZLE_TYPES = {"printer": "printer_extruder_variant", "filament": "filament_extruder_variant",
                "process": "print_extruder_variant"}
# The field that says which extruder each of them is for.
EXTRUDER_IDS = {"printer": "printer_extruder_id", "process": "print_extruder_id"}

# The fields with a value for each of those nozzle types, where one value
# stands for all of them. In any other field a second value means something
# else: a second nozzle_diameter is a second extruder.
# Left out is printer_options_with_variant_2, with two values per nozzle type.
PER_NOZZLE = {
    "printer": frozenset({  # printer_options_with_variant_1
        "nozzle_volume", "retraction_length", "z_hop", "travel_slope", "retract_lift_above", "retract_lift_below",
        "retract_lift_enforce", "z_hop_types", "retraction_speed", "deretraction_speed", "retraction_minimum_travel",
        "retract_when_changing_layer", "wipe", "wipe_distance", "retract_before_wipe", "retract_after_wipe",
        "retract_length_toolchange", "retract_restart_extra", "retract_restart_extra_toolchange",
        "long_retractions_when_cut", "retraction_distances_when_cut", "nozzle_type", "printer_extruder_id",
        "printer_extruder_variant", "hotend_cooling_rate", "hotend_heating_rate", "nozzle_flush_dataset"}),
    "filament": frozenset({  # filament_options_with_variant
        "filament_flow_ratio", "filament_max_volumetric_speed", "filament_ramming_volumetric_speed",
        "filament_pre_cooling_temperature", "filament_ramming_travel_time", "filament_ramming_volumetric_speed_nc",
        "filament_pre_cooling_temperature_nc", "filament_ramming_travel_time_nc", "filament_retract_length_nc",
        "filament_preheat_temperature_delta", "filament_extruder_variant", "filament_retraction_length",
        "filament_z_hop", "filament_z_hop_types", "filament_retract_lift_above", "filament_retract_lift_below",
        "filament_retract_lift_enforce", "filament_retract_restart_extra", "filament_retract_length_toolchange",
        "filament_retract_restart_extra_toolchange", "filament_retraction_speed", "filament_deretraction_speed",
        "filament_retraction_minimum_travel", "filament_retract_when_changing_layer", "filament_wipe",
        "filament_wipe_distance", "filament_retract_before_wipe", "filament_retract_after_wipe",
        "filament_long_retractions_when_cut", "filament_retraction_distances_when_cut", "long_retractions_when_ec",
        "retraction_distances_when_ec", "nozzle_temperature_initial_layer", "nozzle_temperature",
        "filament_flush_volumetric_speed", "filament_flush_temp", "filament_cooling_before_tower",
        "volumetric_speed_coefficients", "filament_adaptive_volumetric_speed", "filament_ironing_flow",
        "filament_ironing_spacing", "filament_ironing_inset", "filament_ironing_speed", "enable_pressure_advance",
        "pressure_advance", "adaptive_pressure_advance", "adaptive_pressure_advance_model",
        "adaptive_pressure_advance_overhangs", "adaptive_pressure_advance_bridges", "fan_min_speed", "fan_max_speed",
        "additional_cooling_fan_speed", "filament_minimal_purge_on_wipe_tower", "filament_multitool_ramming",
        "filament_multitool_ramming_volume", "filament_multitool_ramming_flow", "nozzle_temperature_range_low",
        "nozzle_temperature_range_high", "activate_air_filtration", "activate_air_filtration_during_print",
        "activate_air_filtration_on_completion", "during_print_exhaust_fan_speed", "complete_print_exhaust_fan_speed"}),
    "process": frozenset({  # print_options_with_variant
        "initial_layer_speed", "initial_layer_infill_speed", "outer_wall_speed", "inner_wall_speed",
        "small_perimeter_speed", "small_perimeter_threshold", "small_support_perimeter_speed",
        "small_support_perimeter_threshold", "sparse_infill_speed", "internal_solid_infill_speed", "top_surface_speed",
        "enable_overhang_speed", "overhang_1_4_speed", "overhang_2_4_speed", "overhang_3_4_speed", "overhang_4_4_speed",
        "slowdown_for_curled_perimeters", "bridge_speed", "internal_bridge_speed", "gap_infill_speed", "support_speed",
        "support_interface_speed", "travel_speed", "travel_speed_z", "initial_layer_travel_speed",
        "default_acceleration", "bridge_acceleration", "travel_acceleration", "initial_layer_travel_acceleration",
        "initial_layer_acceleration", "outer_wall_acceleration", "inner_wall_acceleration",
        "sparse_infill_acceleration", "internal_solid_infill_acceleration", "top_surface_acceleration", "default_jerk",
        "outer_wall_jerk", "inner_wall_jerk", "infill_jerk", "top_surface_jerk", "initial_layer_jerk", "travel_jerk",
        "initial_layer_travel_jerk", "default_junction_deviation", "print_extruder_id", "print_extruder_variant",
        "top_solid_infill_flow_ratio"}),
}
