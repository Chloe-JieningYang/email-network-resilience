// Cross-check of department_pair_validation: for every department pair with
// at least 5 direct edges, count reachable and two-path employee pairs before
// and after removing the pair's top contact. Run from the repository root.
#include <algorithm>
#include <cstdio>
#include <fstream>
#include <functional>
#include <iostream>
#include <set>
#include <string>
#include <vector>

using namespace std;

struct Graph {
    vector<vector<int>> outgoing, incoming;
    vector<int> department;
};

struct Counts {
    int reachable = 0, independent = 0;
};

// Counts targets reachable from `source`, and those with two internally
// disjoint paths, while ignoring node `removed` (-1 for none).
Counts measure(const Graph& graph, int source, const vector<int>& targets, int removed) {
    int size = graph.department.size();
    vector<int> order, position(size, -1);
    function<void(int)> visit = [&](int node) {
        position[node] = 0;
        for (int next : graph.outgoing[node]) {
            if (next != removed && position[next] == -1) visit(next);
        }
        order.push_back(node);
    };
    visit(source);
    reverse(order.begin(), order.end());
    for (int i = 0; i < int(order.size()); ++i) position[order[i]] = i;

    // Immediate dominators by the iterative Cooper-Harvey-Kennedy method,
    // using reverse postorder positions to intersect predecessors.
    vector<int> parent(size, -1);
    parent[source] = source;
    bool changed = true;
    while (changed) {
        changed = false;
        for (int node : order) {
            if (node == source) continue;
            int common = -1;
            for (int previous : graph.incoming[node]) {
                if (parent[previous] == -1) continue;
                if (common == -1) common = previous;
                int other = previous;
                while (common != other) {
                    if (position[common] > position[other]) common = parent[common];
                    else other = parent[other];
                }
            }
            if (parent[node] != common) {
                parent[node] = common;
                changed = true;
            }
        }
    }

    Counts result;
    for (int target : targets) {
        if (parent[target] == -1) continue;
        ++result.reachable;
        if (parent[target] != source) continue;
        // A direct edge alone has no intermediate bottleneck. Require an
        // alternative incoming edge reachable without first visiting target.
        for (int previous : graph.incoming[target]) {
            if (previous == source || parent[previous] == -1) continue;
            int node = previous;
            while (position[node] > position[target]) node = parent[node];
            if (node != target) {
                ++result.independent;
                break;
            }
        }
    }
    return result;
}

int main() {
    ifstream labels("data/raw/email-Eu-core-department-labels.txt");
    ifstream edges("data/raw/email-Eu-core.txt");
    ifstream cases("results/tables/department_dependence.csv");
    if (!labels || !edges || !cases) return 1;
    Graph graph;
    int a, b;
    while (labels >> a >> b) {
        if (a >= int(graph.department.size())) graph.department.resize(a + 1, -1);
        graph.department[a] = b;
    }
    graph.outgoing.resize(graph.department.size());
    graph.incoming.resize(graph.department.size());
    set<pair<int,int>> seen;
    while (edges >> a >> b) {
        if (a == b || !seen.emplace(a,b).second) continue;
        graph.outgoing[a].push_back(b);
        graph.incoming[b].push_back(a);
    }
    cout << "sourceDepartment,targetDepartment,directTies,removedEmployee,eligiblePairs,reachableBefore,reachableAfter,independentBefore,independentAfter\n";
    string line;
    getline(cases, line);
    while (getline(cases, line)) {
        int sourceDept, targetDept, ties, lead;
        if (sscanf(line.c_str(), "%d,%d,%d,%d", &sourceDept,&targetDept,&ties,&lead) != 4) return 1;
        if (ties < 5) continue;
        vector<int> sources, targets;
        for (int node = 0; node < int(graph.department.size()); ++node) {
            if (node == lead) continue;
            if (graph.department[node] == sourceDept) sources.push_back(node);
            if (graph.department[node] == targetDept) targets.push_back(node);
        }
        Counts before, after;
        for (int source : sources) {
            Counts original = measure(graph, source, targets, -1);
            Counts reduced = measure(graph, source, targets, lead);
            before.reachable += original.reachable;
            before.independent += original.independent;
            after.reachable += reduced.reachable;
            after.independent += reduced.independent;
        }
        cout << sourceDept << ',' << targetDept << ',' << ties << ',' << lead << ','
             << sources.size()*targets.size() << ',' << before.reachable << ',' << after.reachable
             << ',' << before.independent << ',' << after.independent << '\n';
    }
}
