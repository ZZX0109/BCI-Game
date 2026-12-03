from research.virtual_hand import latent_motion_models as m

rows = [[0.1*r*r + 0.2*c + (r+1)*(-1)**c for c in range(8)] for r in range(1, 7)]
target = [0.42*c + (-1)**c for c in range(8)]
forward = m.fit_family("ar", rows, 1)
reverse = m.fit_family("ar", list(reversed(rows)), 1)
a = forward["reconstruct"]([target])[0]
b = reverse["reconstruct"]([target])[0]
print("AR_max_delta_when_only_training_trial_order_changes", max(abs(x-y) for x,y in zip(a,b)))

nmf = m.fit_family("nmf", rows, 1)
same_shape_elsewhere = [[v + 10.0 for v in row] for row in rows]
print("NMF_outputs_identical_for_changed_heldout_values", nmf["reconstruct"](rows) == nmf["reconstruct"](same_shape_elsewhere))
doc = m.synthetic_traces()
doc["traces"][0]["bounds_rad"] = [0.1]
try:
    m.evaluate(doc)
except Exception as error:
    print("one_element_bounds_exception", type(error).__name__)
