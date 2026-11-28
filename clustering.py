from globe import fibonacci_points, north_indices, scad_params, south_indices

# Parameters from BolDing.scad
params = scad_params()
hole_count = params["hole_count"]
r_inner = params["r_inner"]
cluster_size = 40   # LEDs per power injectie

points = fibonacci_points(hole_count, r_inner)

# Split hemispheres along the data chains
top_leds = [(i, points[i]) for i in north_indices(hole_count)]
bottom_leds = [(i, points[i]) for i in south_indices(hole_count)]

def power_clusters(leds, cluster_size):
    clusters = []
    for i in range(0, len(leds), cluster_size):
        cluster = leds[i:i+cluster_size]
        clusters.append(cluster)
    return clusters

top_clusters = power_clusters(top_leds, cluster_size)
bottom_clusters = power_clusters(bottom_leds, cluster_size)

print("TOP hemisphere power injects:")
for idx, c in enumerate(top_clusters):
    indices = [i for i,_ in c]
    print(f"  Cluster {idx}: LEDs {indices[0]} – {indices[-1]}")

print("\nBOTTOM hemisphere power injects:")
for idx, c in enumerate(bottom_clusters):
    indices = [i for i,_ in c]
    print(f"  Cluster {idx}: LEDs {indices[0]} – {indices[-1]}")

