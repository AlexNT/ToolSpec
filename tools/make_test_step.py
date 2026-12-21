"""Тестова деталь tests/data/bracket.step для розбору STEP (step_faces.py).

Брусок 60x40x12 із заокругленими вертикальними ребрами (циліндри),
бобишка з заокругленим верхом (тор) і отвором з фаскою (конус), півсфера.
Робить Open CASCADE (пакет OCP, у exe не входить). Запуск:
python tools/make_test_step.py tests/data/bracket.step
"""
import sys
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse, BRepAlgoAPI_Cut
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet, BRepFilletAPI_MakeChamfer
from OCP.gp import gp_Pnt, gp_Ax2, gp_Dir
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
from OCP.GeomAbs import GeomAbs_Line
from OCP.BRepAdaptor import BRepAdaptor_Curve

box = BRepPrimAPI_MakeBox(60, 40, 12).Shape()
# заокруглення вертикальних ребер бруска
f = BRepFilletAPI_MakeFillet(box)
exp = TopExp_Explorer(box, TopAbs_EDGE)
while exp.More():
    e = TopoDS.Edge(exp.Current())
    c = BRepAdaptor_Curve(e)
    if c.GetType() == GeomAbs_Line:
        d = c.Line().Direction()
        if abs(d.Z()) > 0.99:
            f.Add(5.0, e)
    exp.Next()
shape = f.Shape()
boss = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(15, 20, 12), gp_Dir(0, 0, 1)), 8, 15).Shape()
shape = BRepAlgoAPI_Fuse(shape, boss).Shape()
dome = BRepPrimAPI_MakeSphere(gp_Pnt(42, 20, 12), 9).Shape()
shape = BRepAlgoAPI_Fuse(shape, dome).Shape()
hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(15, 20, -1), gp_Dir(0, 0, 1)), 4, 40).Shape()
shape = BRepAlgoAPI_Cut(shape, hole).Shape()
# заокруглення верхнього кола бобишки (тор) і фаска верхнього краю отвору (конус)
from OCP.GeomAbs import GeomAbs_Circle
fl = BRepFilletAPI_MakeFillet(shape)
ch_edges = []
exp = TopExp_Explorer(shape, TopAbs_EDGE)
while exp.More():
    e = TopoDS.Edge(exp.Current())
    c = BRepAdaptor_Curve(e)
    if c.GetType() == GeomAbs_Circle:
        circ = c.Circle()
        loc = circ.Location()
        if abs(loc.Z() - 27) < 1e-6 and abs(circ.Radius() - 8) < 1e-6:
            fl.Add(2.0, e)
    exp.Next()
shape = fl.Shape()
cham = BRepFilletAPI_MakeChamfer(shape)
exp = TopExp_Explorer(shape, TopAbs_EDGE)
while exp.More():
    e = TopoDS.Edge(exp.Current())
    c = BRepAdaptor_Curve(e)
    if c.GetType() == GeomAbs_Circle:
        circ = c.Circle()
        if abs(circ.Location().Z() - 27) < 1e-6 and abs(circ.Radius() - 4) < 1e-6:
            cham.Add(1.0, e)
    exp.Next()
shape = cham.Shape()
w = STEPControl_Writer()
w.Transfer(shape, STEPControl_AsIs)
w.Write(sys.argv[1])
