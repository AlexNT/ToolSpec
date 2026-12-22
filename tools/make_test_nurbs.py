"""Тестова деталь tests/data/bracket_nurbs.step: bracket.step, переведена в NURBS.

Усі грані стають B_SPLINE_SURFACE_WITH_KNOTS, а ребра раціональними
B-сплайнами (складені записи «#n=( ... )»), як у CAD для різьби. Робить
Open CASCADE (OCP). Запуск: python tools/make_test_nurbs.py tests/data/bracket.step tests/data/bracket_nurbs.step
"""
import sys
from OCP.STEPControl import STEPControl_Reader, STEPControl_Writer, STEPControl_AsIs
from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp

reader = STEPControl_Reader()
reader.ReadFile(sys.argv[1])
reader.TransferRoots()
shape = BRepBuilderAPI_NurbsConvert(reader.OneShape(), True).Shape()
writer = STEPControl_Writer()
writer.Transfer(shape, STEPControl_AsIs)
writer.Write(sys.argv[2])
props = GProp_GProps()
BRepGProp.VolumeProperties_s(shape, props)
print("volume", props.Mass())
props = GProp_GProps()
BRepGProp.SurfaceProperties_s(shape, props)
print("area", props.Mass())
