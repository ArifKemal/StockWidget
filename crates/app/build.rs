fn main() {
    #[cfg(target_os = "windows")]
    {
        let mut res = winresource::WindowsResource::new();
        for candidate in ["../../assets/stock.ico", "../../../assets/stock.ico"] {
            let ico = std::path::Path::new(candidate);
            if ico.exists() {
                res.set_icon(candidate);
                println!("cargo:rerun-if-changed={candidate}");
                break;
            }
        }
        res.set("ProductName", "StockWidget");
        res.set("FileDescription", "StockWidget — Always-on-top stock & portfolio monitor");
        res.set("CompanyName", "Arif Kemal");
        res.set("LegalCopyright", "MIT License");
        res.set("OriginalFilename", "StockWidget.exe");
        res.set("InternalName", "StockWidget");
        if let Err(err) = res.compile() {
            println!("cargo:warning=winresource compile failed: {err}");
        }
    }
}
