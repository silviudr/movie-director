# Evaluator calibration set

Five real takes from the first run on the GX10 (2026-09-26), with a human verdict for each. The
reference image is a frame from an earlier H3 render, used as Marlowe's placeholder.

`cases.json` records who each shot must show, whether a person reviewing the frames would keep the
take, and why. `test_evaluator_calibration.py` scores every case with the live evaluator and
reports agreement, so a change to the evaluator's prompt or threshold is measured against the same
ground truth rather than against impressions.

Shot 002 (seed 1635329513) is deliberately labelled *pass* although the evaluator kept flagging its
mouth: it is soft mid-word, which is normal at this resolution and invisible in motion, unlike the
gaping hole in the other take of the same shot. That distinction is the point of the case.

Add cases when the evaluator gets something wrong in a real run. Keep the verdict honest: shot 000
was first labelled "Marlowe missing", which was wrong -- its prompt says nobody is visible yet.
