import matplotlib.pyplot as plt

from globe import fibonacci_points, scad_params

# Parameters from BolDing.scad
params = scad_params()
hole_count = params["hole_count"]
r_inner = params["r_inner"]

points = [tuple(p) for p in fibonacci_points(hole_count, r_inner)]
indices = list(range(hole_count))

xs, ys, zs = zip(*points)

# Plot
fig = plt.figure()
ax = fig.add_subplot(111, projection='3d')

scatter = ax.scatter(
    xs, ys, zs,
    c=indices,
    cmap='coolwarm'
)

# Label some points (avoid clutter)
step = 1;
for i in range(0, hole_count, step):
    ax.text(xs[i], ys[i], zs[i], str(i), fontsize=8)

ax.set_title("Fibonacci Sphere LED Order (Blue → Red)")
ax.set_xlabel("X (mm)")
ax.set_ylabel("Y (mm)")
ax.set_zlabel("Z (mm)")

fig.colorbar(scatter, ax=ax, label="LED index")
plt.show()

