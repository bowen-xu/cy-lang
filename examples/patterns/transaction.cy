class Account:
    balance: int64

    def __init__(self, balance: int64):
        self.balance = balance

class Transaction:
    account: ref[Account]
    snapshot: int64

    def __init__(self, account: ref[Account]):
        self.account = account
        self.snapshot = account().balance

    def debit(self, amount: int64):
        self.account().balance = self.account().balance - amount

    def rollback(self):
        self.account().balance = self.snapshot

def main() -> int64:
    account = Account(100)
    transaction = Transaction(ref(account))
    transaction.debit(30)
    transaction.rollback()
    return account.balance
