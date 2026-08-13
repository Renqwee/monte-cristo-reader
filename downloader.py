import logging
import os
import time
import requests

logger = logging.getLogger(__name__)


class BookDownloader:
    """Handles downloading raw book text from Project Gutenberg with retry logic and mirror fallbacks."""

    def __init__(self, book_id: int = 1184, output_dir: str = "assets"):
        self.book_id = book_id
        self.output_dir = output_dir
        # Primary URL and standard Gutenberg mirror URLs
        self.urls = [
            f"https://www.gutenberg.org/cache/epub/{self.book_id}/pg{self.book_id}.txt",
            f"https://www.gutenberg.org/files/{self.book_id}/{self.book_id}-0.txt",
            f"https://gutenberg.org/ebooks/{self.book_id}.txt.utf-8"
        ]
        os.makedirs(self.output_dir, exist_ok=True)
        self.output_path = os.path.join(self.output_dir, "raw_book.txt")

    def download(self) -> str:
        """Downloads the book with retries and fallback mirrors if it doesn't already exist locally."""
        if os.path.exists(self.output_path):
            logger.info(f"Book already exists locally at {self.output_path}")
            return self.output_path

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

        for url in self.urls:
            logger.info(f"Attempting to download book ID {self.book_id} from: {url}")
            for attempt in range(3):  # Try 3 times per URL
                try:
                    response = requests.get(url, headers=headers, timeout=30)
                    response.raise_for_status()

                    # Fix encoding for Gutenberg text files
                    response.encoding = "utf-8"

                    with open(self.output_path, "w", encoding="utf-8") as f:
                        f.write(response.text)

                    logger.info(f"Successfully downloaded and saved to {self.output_path}")
                    return self.output_path

                except requests.exceptions.RequestException as e:
                    logger.warning(f"Attempt {attempt + 1} failed for {url}: {e}")
                    time.sleep(3)  # Wait 3 seconds before retrying

        raise RuntimeError(f"Failed to download book ID {self.book_id} after trying all available mirrors.")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    downloader = BookDownloader()
    downloader.download()