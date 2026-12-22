pub trait Fetch {
    async fn fetch(&self) -> u32;
}
