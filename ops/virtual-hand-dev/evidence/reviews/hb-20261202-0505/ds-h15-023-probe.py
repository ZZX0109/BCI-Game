from research.virtual_hand import latent_motion_models as m

rows = [[0.1*r*r + 0.2*c + (r+1)*(-1)**c for c in range(8)] for r in range(1,7)]
target = [0.42*c+(-1)**c for c in range(8)]
other = [0.1*c*c-0.23 for c in range(8)]
base = m.fit_family("ar", rows, 1)
reverse = m.fit_family("ar", list(reversed(rows)), 1)
predict = lambda model, data: model["reconstruct"](data)
delta = lambda a, b: max(abs(x-y) for x,y in zip(a,b))
print("same target, reverse training rows, max delta", delta(predict(base,[target])[0],predict(reverse,[target])[0]))
print("same target, change held-out row position, max delta", delta(predict(base,[target,other])[0],predict(base,[other,target])[1]))
nmf = m.fit_family("nmf", rows, 1)
print("changed held-out rows change NMF reconstruction",predict(nmf,[target]) != predict(nmf,[other]))
doc=m.synthetic_traces()
doc["traces"][0]["bounds_rad"]=[0.1]
try: m.evaluate(doc)
except Exception as error: print("one-value bounds exception",type(error).__name__)
