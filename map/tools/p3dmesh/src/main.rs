//! p3dmesh <list.tsv> <out.jsonl> [max_faces]
//! list.tsv: «ключ<TAB>путь к .p3d» на строку. На выходе — по строке JSON на модель:
//! один видимый LOD (самый подробный, где не больше max_faces треугольников, по умолчанию 8000) с вершинами,
//! треугольниками, секциями и текстурами.
#[macro_use]
mod support;
mod odol;

use std::fs::File;
use std::io::{BufRead, BufReader, BufWriter, Write};

use odol::{MeshLods, Odol, ReadOptions};
use serde_json::json;

const MAX_FACES: u32 = 8000;

fn export(path: &str, max_faces: u32) -> Result<serde_json::Value, String> {
    let listing = Odol::read(&mut File::open(path).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    let visual: Vec<_> = listing.lods.iter().filter(|l| l.resolution < 1000.0 && l.face_count > 0).collect();
    let pick = visual
        .iter()
        .find(|l| l.face_count <= max_faces)
        .or(visual.last())
        .ok_or("нет видимого LOD")?;
    let res = pick.resolution;
    let model = Odol::read_with(
        &mut File::open(path).map_err(|e| e.to_string())?,
        &ReadOptions::new().meshes(MeshLods::Resolutions(vec![res])),
    )
    .map_err(|e| e.to_string())?;
    let lod = model.lods.iter().find(|l| l.resolution == res).ok_or("LOD пропал")?;
    let mesh = lod.mesh.as_ref().ok_or_else(|| lod.mesh_error.clone().unwrap_or_default())?;
    let pos: Vec<f32> = mesh.positions.iter().flat_map(|p| p.iter().map(|v| (v * 100.0).round() / 100.0)).collect();
    let uv: Vec<f32> = mesh.uvs.iter().flat_map(|p| p.iter().map(|v| (v * 1000.0).round() / 1000.0)).collect();
    let uv1: Vec<f32> = mesh.second_uvs.iter().flat_map(|p| p.iter().map(|v| (v * 1000.0).round() / 1000.0)).collect();
    let tri: Vec<u32> = mesh.triangles.iter().flatten().copied().collect();
    let sec: Vec<[i64; 4]> = mesh
        .sections
        .iter()
        .map(|s| {
            [
                s.first_triangle as i64,
                s.triangle_count as i64,
                s.texture.map(|t| t as i64).unwrap_or(-1),
                s.material.map(|m| m as i64).unwrap_or(-1),
            ]
        })
        .collect();
    let mats: Vec<_> = lod
        .materials
        .iter()
        .map(|m| {
            let stages: Vec<_> = m
                .stages
                .iter()
                .map(|s| json!([s.texture, s.uv_source, s.transform.aside, s.transform.up, s.transform.pos]))
                .collect();
            json!({"name": m.name, "shader": m.pixel_shader, "stages": stages})
        })
        .collect();
    Ok(json!({
        "res": res, "textures": lod.textures, "pos": pos, "uv": uv, "uv1": uv1, "tri": tri, "sec": sec, "mats": mats,
        "bbox": [model.bbox_min, model.bbox_max], "center": model.bounding_center,
    }))
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let list = BufReader::new(File::open(&args[1]).expect("список"));
    let mut out = BufWriter::new(File::create(&args[2]).expect("выход"));
    let max_faces = args.get(3).and_then(|s| s.parse().ok()).unwrap_or(MAX_FACES);
    let (mut ok, mut bad) = (0, 0);
    for line in list.lines() {
        let line = line.unwrap();
        let mut it = line.splitn(2, '\t');
        let (key, path) = (it.next().unwrap(), it.next().unwrap_or(""));
        let v = match export(path, max_faces) {
            Ok(mut v) => {
                ok += 1;
                v["key"] = json!(key);
                v
            }
            Err(e) => {
                bad += 1;
                json!({"key": key, "error": e})
            }
        };
        writeln!(out, "{}", v).unwrap();
    }
    eprintln!("готово: {ok}, ошибок: {bad}");
}
