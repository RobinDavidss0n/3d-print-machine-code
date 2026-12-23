; 3d-print-machine-code/end/end.gcode
; Bambu stock P1S end G-code (OrcaSlicer 2.5.3) + SteinWipe block, for all nozzles
;===== date: 20230428 =====================
M400 ; wait for buffer to clear
G92 E0 ; zero the extruder
G1 E-0.8 F1800 ; retract
G1 Z{max_layer_z + 0.5} F900 ; lower z a little
G1 X65 Y245 F12000 ; move to safe pos 
G1 Y265 F3000

G1 X65 Y245 F12000
G1 Y265 F3000
M140 S0 ; turn off bed
M106 S0 ; turn off fan
M106 P2 S0 ; turn off remote part cooling fan
M106 P3 S0 ; turn off chamber cooling fan

G1 X100 F12000 ; wipe
; pull back filament to AMS
M620 S255
G1 X20 Y50 F12000
G1 Y-3
{if printer_notes =~ /.*^(steinwipe_at_end)$.*/}
; The filament is cut here and isn't needed hot any more. The AMS takes about
; 20 s to wind it back, with the head held over the chute: cool meanwhile, so
; less runs out and the strings that do go stiff.
M106 P1 S255
M104 S{nozzle_temperature[current_extruder] - 35}
{endif}
T255
G1 X65 F12000
G1 Y265
{if printer_notes =~ /.*^(steinwipe_at_end)$.*/}
; Snap the strings off before any wipe, which would fold them onto the nozzle:
; the shake from the start code.
M400
G1 X70 F9000
G1 X76 F15000
G1 X65 F15000
G1 X76 F15000
G1 X65 F15000
G1 X80 F6000
G1 X95 F15000
G1 X80 F15000
{endif}
G1 X100 F12000 ; wipe
M621 S255
{if printer_notes =~ /.*^(steinwipe_at_end)$.*/}
;___________ wipe while soft, and once more when it has stopped oozing ____________
; The rubber wiper only takes plastic off while it is still soft.
M104 S{nozzle_temperature[current_extruder] - 75}
G1 X165 F15000 ; wipe on the silicone mouth on the way out
G0 X158 Y258
{template_custom_gcode}
G1 X65 Y245 F12000 ; back over the chute, the same way in as above
G1 Y265 F3000
M109 S{nozzle_temperature[current_extruder] - 75} ; wait over the chute while it cools
G1 X165 F15000 ; wipe on the silicone mouth on the way out
G0 X158 Y258
{template_custom_gcode}
G1 X65 Y245 F12000 ; back over the chute, the same way in as above
G1 Y265 F3000
G1 X100 F12000 ; park over the chute, as the stock code does
M400
{endif}
M104 S0 ; turn off hotend

M622.1 S1 ; for prev firware, default turned on
M1002 judge_flag timelapse_record_flag
M622 J1
    M400 ; wait all motion done
    M991 S0 P-1 ;end smooth timelapse at safe pos
    M400 S3 ;wait for last picture to be taken
M623; end of "timelapse_record_flag"

M400 ; wait all motion done
M17 S
M17 Z0.4 ; lower z motor current to reduce impact if there is something in the bottom
{if (max_layer_z + 100.0) < 250}
    G1 Z{max_layer_z + 100.0} F600
    G1 Z{max_layer_z +98.0}
{else}
    G1 Z250 F600
    G1 Z248
{endif}
M400 P100
M17 R ; restore z current

M220 S100  ; Reset feedrate magnitude
M201.2 K1.0 ; Reset acc magnitude
M73.2   R1.0 ;Reset left time magnitude
M1002 set_gcode_claim_speed_level : 0

M17 X0.8 Y0.8 Z0.5 ; lower motor current to 45% power

M106 P1 S0 ; turn off the fan that cooled the nozzle
