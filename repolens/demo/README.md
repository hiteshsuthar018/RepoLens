# ParcelPost (fictional)
A synthetic parcel estimate service used to demonstrate RepoLens. It is not a real carrier.

The service calculates delivery fees from parcel weight and an express delivery flag.
The network pricing client retries only transient failures using bounded backoff.
Orders and customer information are not stored.
