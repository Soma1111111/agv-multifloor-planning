#[cfg(all(
    not(test),
    feature = "dynamic-linking",
    any(target_os = "macos", target_os = "linux"), not(target_feature = "crt-static"),
))]
use fframes_dylib as _;
use demo_film::{DemoFilmMedia, DemoFilmVideo};
use fframes::{CombinedMediaProvider, EncoderOptions, MediaDirectory, MediaProvider, RenderOptions, StaticMediaProvider, cli};
use fframes::cli::clap; // the derive below expands to `clap::...`
use std::process::ExitCode;

/// This video has no flags of its own; the standard ones of `fframes::cli` (render, frame,
/// strip, inspect, ...) are listed by `cargo run --release -- --help`.
#[derive(Debug, clap::Args)]
struct VideoArgs {}

fn main() -> ExitCode {
    let args = cli::parse::<VideoArgs>();
    let media = DemoFilmMedia::prepare().expect("media");
    // The Blender clips are too large to embed in the binary; they are read from `footage/`.
    let folder = MediaDirectory::read_folder(concat!(env!("CARGO_MANIFEST_DIR"), "/footage")).expect("footage");
    let footage = folder.process_media_source().expect("footage");
    let all = CombinedMediaProvider::from([&media as &dyn MediaProvider, &footage]);
    let video = DemoFilmVideo::new(&media);

    cli::new(
        &video,
        RenderOptions {
            media: Some(&all),
            default_font: "Inter",
            video_encoder_options: EncoderOptions {
                preferred_encoder: Some("libx264"),
                codec_params: Some(&[("crf", "18"), ("preset", "medium"), ("tune", "animation")]),
                ..Default::default()
            },
            ..Default::default()
        },
    )
    .args(args)
    .default_output("demo_film.mp4")
    .run()
}
