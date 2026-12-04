---- MODULE TrafficLight ----
VARIABLE color

Init == color = "red"
Advance ==
    color' = IF color = "red" THEN "green"
             ELSE IF color = "green" THEN "yellow"
             ELSE "red"
Next == Advance
Spec == Init /\ [][Next]_color

NoRedToYellow == [][color = "red" => color' # "yellow"]_color
NoGreenToRed  == [][color = "green" => color' # "red"]_color
====